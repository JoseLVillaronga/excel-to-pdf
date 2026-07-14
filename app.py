import os
import uuid
import subprocess
import logging
from datetime import datetime, timedelta
from flask import Flask, render_template, request, jsonify, send_from_directory, abort
from werkzeug.utils import secure_filename

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

app = Flask(__name__)

# Configuration
PORT = 8400
UPLOAD_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'uploads')
CONVERTED_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'converted')
LIBREOFFICE_PROFILE_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tmp_libreoffice_profile')
ALLOWED_EXTENSIONS = {'xlsx', 'xls'}
MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16 MB limit

app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['CONVERTED_FOLDER'] = CONVERTED_FOLDER
app.config['MAX_CONTENT_LENGTH'] = MAX_CONTENT_LENGTH

import threading

# Ensure directories exist
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(CONVERTED_FOLDER, exist_ok=True)
os.makedirs(LIBREOFFICE_PROFILE_FOLDER, exist_ok=True)

# Job tracking in-memory (thread-safe)
jobs = {}
jobs_lock = threading.Lock()

def update_job_status(job_id, status, error=None, data=None):
    with jobs_lock:
        jobs[job_id] = {
            'status': status,
            'error': error,
            'data': data,
            'updated_at': datetime.now()
        }

def get_job_status(job_id):
    with jobs_lock:
        return jobs.get(job_id)

def adjust_excel_page_setup(file_path):
    """
    Attempts to load the Excel file and adjust the page setup of all worksheets
    so that all columns fit on a single page width.
    Only supports .xlsx files via openpyxl. Fails gracefully if not possible.
    """
    try:
        import openpyxl
        wb = openpyxl.load_workbook(file_path)
        modified = False
        for ws in wb.worksheets:
            # Enable Fit To Page
            ws.page_setup.fitToPage = True
            # Fit to 1 page wide
            ws.page_setup.fitToWidth = 1
            # Unconstrained height (0 allows it to span multiple pages vertically)
            ws.page_setup.fitToHeight = 0
            modified = True
            
        if modified:
            wb.save(file_path)
            logger.info(f"Ajustadas propiedades de visualización/impresión para ajustar columnas en: {file_path}")
    except Exception as e:
        logger.warning(f"No se pudo ajustar el diseño de página del Excel ({file_path}): {e}. Se procederá con la conversión por defecto.")

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def clean_old_files():
    """Deletes uploaded and converted files older than 15 minutes to preserve disk space."""
    now = datetime.now()
    expiration_time = now - timedelta(minutes=15)
    
    # Clean uploads folder
    for folder in [UPLOAD_FOLDER, CONVERTED_FOLDER, LIBREOFFICE_PROFILE_FOLDER]:
        if not os.path.exists(folder):
            continue
        for root, dirs, files in os.walk(folder):
            for file in files:
                file_path = os.path.join(root, file)
                try:
                    file_modified = datetime.fromtimestamp(os.path.getmtime(file_path))
                    if file_modified < expiration_time:
                        os.remove(file_path)
                        logger.info(f"Cleaned up expired file: {file_path}")
                except Exception as e:
                    logger.error(f"Error deleting file {file_path}: {e}")
                    
    # Clean up memory job tracking
    with jobs_lock:
        expired_jobs = []
        for j_id, j_info in jobs.items():
            if j_info['updated_at'] < expiration_time:
                expired_jobs.append(j_id)
        for j_id in expired_jobs:
            del jobs[j_id]
            logger.info(f"Cleaned up expired job from memory: {j_id}")

@app.route('/')
def index():
    # Trigger self-cleanup on home page load
    clean_old_files()
    return render_template('index.html')

def convert_file_async(job_id, input_path, base_name, unique_id):
    try:
        # Adjust page setup to fit all columns to one page wide if possible
        adjust_excel_page_setup(input_path)

        profile_path = os.path.join(LIBREOFFICE_PROFILE_FOLDER, f"profile_{unique_id}")
        cmd = [
            'libreoffice',
            f'-env:UserInstallation=file://{profile_path}',
            '--headless',
            '--convert-to', 'pdf',
            '--outdir', app.config['CONVERTED_FOLDER'],
            input_path
        ]
        
        logger.info(f"Ejecutando comando de conversión en segundo plano para el trabajo {job_id}: {' '.join(cmd)}")
        
        # Execute conversion with 45 seconds timeout
        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=45)
        
        # Clean up input Excel file immediately to save space
        if os.path.exists(input_path):
            os.remove(input_path)
            
        # Clean up temporary profile folder
        if os.path.exists(profile_path):
            try:
                import shutil
                shutil.rmtree(profile_path)
            except Exception as pe:
                logger.warning(f"No se pudo eliminar el perfil temporal de LibreOffice para el trabajo {job_id}: {pe}")
        
        if result.returncode != 0:
            logger.error(f"Error de LibreOffice para el trabajo {job_id} (code={result.returncode}): {result.stderr}")
            update_job_status(job_id, 'failed', error='Error durante la conversión a PDF.')
            return
            
        expected_pdf_name = f"{base_name}_{unique_id}.pdf"
        output_pdf_path = os.path.join(app.config['CONVERTED_FOLDER'], expected_pdf_name)
        if not os.path.exists(output_pdf_path):
            logger.error(f"El archivo PDF no se generó para el trabajo {job_id}. Comando output: {result.stdout}")
            update_job_status(job_id, 'failed', error='El conversor no generó el archivo PDF.')
            return
            
        logger.info(f"Conversión exitosa para el trabajo {job_id}. PDF generado: {output_pdf_path}")
        
        update_job_status(job_id, 'completed', data={
            'filename': expected_pdf_name,
            'original_name': f"{base_name}.pdf",
            'download_url': f"/download/{expected_pdf_name}?download=true",
            'preview_url': f"/download/{expected_pdf_name}"
        })
        
    except subprocess.TimeoutExpired:
        logger.error(f"La conversión para el trabajo {job_id} excedió el tiempo límite de 45 segundos.")
        if os.path.exists(input_path):
            os.remove(input_path)
        update_job_status(job_id, 'failed', error='La conversión tardó demasiado y fue cancelada.')
    except Exception as e:
        logger.exception(f"Error inesperado procesando el trabajo {job_id}: {e}")
        if os.path.exists(input_path):
            os.remove(input_path)
        update_job_status(job_id, 'failed', error=f"Ocurrió un error inesperado: {str(e)}")

@app.route('/upload', methods=['POST'])
def upload_file():
    clean_old_files()
    
    if 'file' not in request.files:
        return jsonify({'error': 'No se encontró el campo de archivo en la petición.'}), 400
        
    file = request.files['file']
    
    if file.filename == '':
        return jsonify({'error': 'No se seleccionó ningún archivo.'}), 400
        
    if not file or not allowed_file(file.filename):
        return jsonify({'error': 'Tipo de archivo no permitido. Solo se aceptan archivos .xlsx y .xls.'}), 400
        
    try:
        # Secure filename and make it unique using UUID to avoid overlaps
        orig_filename = secure_filename(file.filename)
        unique_id = uuid.uuid4().hex
        base_name, ext = os.path.splitext(orig_filename)
        unique_input_name = f"{base_name}_{unique_id}{ext}"
        input_path = os.path.join(app.config['UPLOAD_FOLDER'], unique_input_name)
        
        # Save the uploaded Excel file
        file.save(input_path)
        logger.info(f"Archivo guardado para procesamiento: {input_path}")
        
        # Start conversion job asynchronously
        job_id = uuid.uuid4().hex
        update_job_status(job_id, 'processing')
        
        # Start conversion in background thread
        thread = threading.Thread(
            target=convert_file_async,
            args=(job_id, input_path, base_name, unique_id)
        )
        thread.daemon = True
        thread.start()
        
        logger.info(f"Trabajo de conversión iniciado: {job_id}")
        
        return jsonify({
            'success': True,
            'status': 'processing',
            'job_id': job_id
        })
        
    except Exception as e:
        logger.exception(f"Error inesperado al iniciar trabajo de procesamiento: {e}")
        return jsonify({'error': f"Ocurrió un error inesperado: {str(e)}"}), 500

@app.route('/status/<job_id>', methods=['GET'])
def get_status(job_id):
    job = get_job_status(job_id)
    if not job:
        return jsonify({'error': 'No se encontró el trabajo especificado o ha expirado.'}), 404
        
    return jsonify({
        'status': job['status'],
        'error': job['error'],
        'data': job['data']
    })

@app.route('/download/<filename>')
def download_file(filename):
    # Sanitize the filename to prevent directory traversal
    filename = secure_filename(filename)
    as_attachment = request.args.get('download', 'false').lower() == 'true'
    
    pdf_path = os.path.join(app.config['CONVERTED_FOLDER'], filename)
    if not os.path.exists(pdf_path):
        abort(404)
        
    return send_from_directory(
        app.config['CONVERTED_FOLDER'],
        filename,
        as_attachment=as_attachment,
        download_name=filename.rsplit('_', 1)[0] + '.pdf' if '_' in filename else filename
    )

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=PORT, debug=True)
