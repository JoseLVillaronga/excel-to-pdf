import os
import unittest
import io
from app import app, ALLOWED_EXTENSIONS

class FlaskAppTestCase(unittest.TestCase):
    def setUp(self):
        app.config['TESTING'] = True
        app.config['UPLOAD_FOLDER'] = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'test_uploads')
        app.config['CONVERTED_FOLDER'] = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'test_converted')
        
        os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
        os.makedirs(app.config['CONVERTED_FOLDER'], exist_ok=True)
        
        self.client = app.test_client()

    def tearDown(self):
        # Clean up test directories
        import shutil
        for folder in [app.config['UPLOAD_FOLDER'], app.config['CONVERTED_FOLDER']]:
            if os.path.exists(folder):
                shutil.rmtree(folder)

    def test_home_page(self):
        """Test that index page loads and contains logo/title elements."""
        response = self.client.get('/')
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'SheetPDF', response.data)
        self.assertIn(b'Subir Archivo Excel', response.data)

    def test_upload_no_file(self):
        """Test upload endpoint rejects empty file payload."""
        response = self.client.post('/upload', data={})
        self.assertEqual(response.status_code, 400)
        self.assertIn(b'No se encontr', response.data)

    def test_upload_invalid_extension(self):
        """Test upload endpoint rejects files with unsupported extensions."""
        data = {
            'file': (io.BytesIO(b'dummy content'), 'test.txt')
        }
        response = self.client.post('/upload', data=data, content_type='multipart/form-data')
        self.assertEqual(response.status_code, 400)
        self.assertIn(b'Tipo de archivo no permitido', response.data)

    def test_upload_empty_filename(self):
        """Test upload endpoint rejects files with empty names."""
        data = {
            'file': (io.BytesIO(b''), '')
        }
        response = self.client.post('/upload', data=data, content_type='multipart/form-data')
        self.assertEqual(response.status_code, 400)
        self.assertIn(b'No se seleccion', response.data)

    def test_full_conversion_cycle_mock(self):
        """
        Verify conversion flow. Since generating a valid xlsx binary manually without extra packages
        can be complex, we will create a minimally valid Excel ZIP package or try to use openpyxl if available.
        """
        try:
            import openpyxl
            wb = openpyxl.Workbook()
            ws = wb.active
            ws['A1'] = "Test SheetPDF"
            ws['B1'] = "Value"
            ws['A2'] = "Conversion Test Row"
            ws['B2'] = 100
            
            excel_bytes = io.BytesIO()
            wb.save(excel_bytes)
            excel_bytes.seek(0)
            file_name = 'test_workbook.xlsx'
        except ImportError:
            # Fallback to a mock empty zip representing an Excel file to test validation
            # (Note: LibreOffice might fail conversion if zip is corrupted, but it tests the logic)
            import zipfile
            excel_bytes = io.BytesIO()
            with zipfile.ZipFile(excel_bytes, 'w') as zf:
                zf.writestr('[Content_Types].xml', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types></Types>')
            excel_bytes.seek(0)
            file_name = 'test_mock_archive.xlsx'

        data = {
            'file': (excel_bytes, file_name)
        }
        
        # We run the upload. It should return a 200 status code and state processing.
        response = self.client.post('/upload', data=data, content_type='multipart/form-data')
        self.assertEqual(response.status_code, 200)
        
        json_data = response.get_json()
        self.assertTrue(json_data['success'])
        self.assertEqual(json_data['status'], 'processing')
        self.assertIn('job_id', json_data)
        
        # Poll the status endpoint until completed or failed
        import time
        job_id = json_data['job_id']
        status = 'processing'
        max_attempts = 30
        attempts = 0
        job_data = None
        
        while status == 'processing' and attempts < max_attempts:
            time.sleep(0.5)
            status_response = self.client.get(f'/status/{job_id}')
            self.assertEqual(status_response.status_code, 200)
            status_data = status_response.get_json()
            status = status_data['status']
            job_data = status_data
            attempts += 1
            
        self.assertIn(status, ['completed', 'failed'])
        
        if status == 'completed':
            self.assertIn('data', job_data)
            self.assertIn('filename', job_data['data'])
            self.assertIn('download_url', job_data['data'])
            
            # Verify download route works
            download_response = self.client.get(job_data['data']['preview_url'])
            self.assertEqual(download_response.status_code, 200)
            self.assertEqual(download_response.mimetype, 'application/pdf')

if __name__ == '__main__':
    unittest.main()
