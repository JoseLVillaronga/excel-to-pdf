import os
import uuid
import subprocess
import logging
import shutil
import threading
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor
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
MAX_JOBS = 200  # Max concurrent job entries in memory to prevent unbounded growth
CLEANUP_INTERVAL_SECONDS = 300  # 5 minutes between cleanup cycles

app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['CONVERTED_FOLDER'] = CONVERTED_FOLDER
app.config['MAX_CONTENT_LENGTH'] = MAX_CONTENT_LENGTH

# Ensure directories exist
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(CONVERTED_FOLDER, exist_ok=True)
os.makedirs(LIBREOFFICE_PROFILE_FOLDER, exist_ok=True)

# Thread-safe job tracking with bounded size (prevents unbounded memory growth)
jobs = {}
jobs_lock = threading.Lock()

# Thread pool to limit concurrent LibreOffice processes (prevents processor/memory exhaustion)
# max_workers=3 allows 3 concurrent conversions maximum
executor = ThreadPoolExecutor(max_workers=3)


def update_job_status(job_id, status, error=None, data=None):
    with jobs_lock:
        jobs[job_id] = {
            'status': status,
            'error': error,
            'data': data,
            'updated_at': datetime.now()
        }
        # Enforce maximum size to prevent memory exhaustion from dictionary growth
        if len(jobs) > MAX_JOBS:
            oldest = min(jobs.keys(), key=lambda k: jobs[k]['updated_at'])
            del jobs[oldest]


def get_job_status(job_id):
    with jobs_lock:
        return jobs.get(job_id)


def adjust_excel_page_setup(file_path):
    """
    Attempts to load the Excel file and adjust the page setup of all worksheets
    so that all columns fit on a single page width.
    Only supports .xlsx files via openpyxl. Fails gracefully if not possible.
    Closes workbook explicitly to free resources.
    """
    wb = None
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
    finally:
        if wb is not None:
            try:
                wb.close()
            except Exception:
                pass


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def clean_old_files():
    """Deletes uploaded and converted files older than 15 minutes to preserve disk space.
    Uses os.scandir() instead of os.walk() for better performance (single syscall per entry).
    Also cleans up expired job entries from memory."""
    now = datetime.now()
    expiration_time = now - timedelta(minutes=15)

    # Clean uploads, converted, and libreoffice profile folders using scandir (faster than os.walk)
    for folder in [UPLOAD_FOLDER, CONVERTED_FOLDER, LIBREOFFICE_PROFILE_FOLDER]:
        if not os.path.exists(folder):
            continue
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    if entry.is_file():
                        try:
                            file_modified = datetime.fromtimestamp(entry.stat().st_mtime)
                            if file_modified < expiration_time:
                                os.remove(entry.path)
                                logger.info(f"Cleaned up expired file: {entry.path}")
                        except Exception as e:
                            logger.error(f"Error deleting file {entry.path}: {e}")
        except Exception as e:
            logger.error(f"Error scanning directory {folder}: {e}")

    # Clean up expired job tracking entries from memory
    with jobs_lock:
        expired_jobs = []
        for j_id, j_info in jobs.items():
            if j_info['updated_at'] < expiration_time:
                expired_jobs.append(j_id)
        for j_id in expired_jobs:
            del jobs[j_id]
            logger.info(f"Cleaned up expired job from memory: {j_id}")


def start_periodic_cleanup():
    """Starts a background daemon thread that runs clean_old_files() periodically."""
    def cleanup_loop():
        while True:
            threading.Event().wait(CLEANUP_INTERVAL_SECONDS)
            try:
                clean_old_files()
                logger.debug("Periodic cleanup completed.")
            except Exception as e:
                logger.error(f"Error in periodic cleanup: {e}")

    cleanup_thread = threading.Thread(target=cleanup_loop, daemon=True)
    cleanup_thread.start()
    logger.info(f"Periodic cleanup started (interval={CLEANUP_INTERVAL_SECONDS}s)")


# Start the background cleanup thread on module load
start_periodic_cleanup()


@app.route('/')
def index():
    return render_template('index.html')


def convert_file_async(job_id, input_path, base_name, unique_id):
    """
    Converts an Excel file to PDF using LibreOffice in a subprocess.
    Uses Popen with manual timeout control to ensure child processes are killed on timeout.
    """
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

        # Use Popen with explicit kill on timeout to prevent orphaned processes
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            stdout, stderr = proc.communicate(timeout=45)
            result = subprocess.CompletedProcess(cmd, proc.returncode, stdout, stderr)
        except subprocess.TimeoutExpired:
            logger.warning(f"La conversión para el trabajo {job_id} excedió el tiempo límite de 45 segundos. Matando proceso...")
            proc.kill()
            try:
                stdout, stderr = proc.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                # Force kill if graceful kill fails
                proc.kill()
                stdout, stderr = proc.communicate(timeout=2)
            result = subprocess.CompletedProcess(cmd, -9, stdout, stderr)

        # Clean up input Excel file immediately to save space
        input_existed = os.path.exists(input_path)
        if input_existed:
            try:
                os.remove(input_path)
            except Exception as e:
                logger.warning(f"No se pudo eliminar el archivo de entrada {input_path}: {e}")

        # Clean up temporary LibreOffice profile folder
        if os.path.exists(profile_path):
            try:
                shutil.rmtree(profile_path)
            except Exception as pe:
                logger.warning(f"No se pudo eliminar el perfil temporal de LibreOffice para el trabajo {job_id}: {pe}")

        # If process was killed due to timeout, mark as failed
        if result.returncode == -9:
            logger.error(f"La conversión para el trabajo {job_id} fue cancelada por timeout.")
            update_job_status(job_id, 'failed', error='La conversión tardó demasiado y fue cancelada.')
            return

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

    except Exception as e:
        logger.exception(f"Error inesperado procesando el trabajo {job_id}: {e}")
        # Clean up input file if not yet removed
        try:
            if os.path.exists(input_path):
                os.remove(input_path)
        except Exception:
            pass
        update_job_status(job_id, 'failed', error=f"Ocurrió un error inesperado: {str(e)}")


@app.route('/upload', methods=['POST'])
def upload_file():
    # Clean old files on upload (supplementary to periodic cleanup)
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

        # Submit to ThreadPoolExecutor instead of creating unbounded threads
        # This limits concurrent LibreOffice processes to max_workers (3)
        executor.submit(convert_file_async, job_id, input_path, base_name, unique_id)

        logger.info(f"Trabajo de conversión iniciado: {job_id} (pool queued)")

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
    # Also run cleanup on status checks to prevent stale accumulation
    clean_old_files()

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
    # Also run cleanup on downloads to prevent stale accumulation
    clean_old_files()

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
    # Use environment variable for debug mode instead of hardcoding True
    # This prevents Flask from retaining request histories indefinitely in production
    debug_mode = os.environ.get('FLASK_DEBUG', 'false').lower() in ('true', '1', 'yes')
    app.run(host='0.0.0.0', port=PORT, debug=debug_mode)