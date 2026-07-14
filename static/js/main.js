/* ==========================================================================
   SheetPDF - Frontend Core Javascript Logic
   ========================================================================== */

document.addEventListener('DOMContentLoaded', () => {
    // DOM Elements
    const dropZone = document.getElementById('drop-zone');
    const dropZoneLabel = document.getElementById('drop-zone-label');
    const fileInput = document.getElementById('file-input');
    const browseBtn = document.getElementById('browse-btn');
    
    const uploadSection = document.getElementById('upload-section');
    const statusSection = document.getElementById('status-section');
    const resultSection = document.getElementById('result-section');
    const historySection = document.getElementById('history-section');
    
    const statusTitle = document.getElementById('status-title');
    const statusMessage = document.getElementById('status-message');
    const progressBar = document.getElementById('progress-bar');
    
    const resultFileInfo = document.getElementById('result-file-info');
    const downloadBtn = document.getElementById('download-btn');
    const pdfViewer = document.getElementById('pdf-viewer');
    const convertAnotherBtn = document.getElementById('convert-another-btn');
    const historyList = document.getElementById('history-list');

    // Allowed extensions
    const ALLOWED_EXTENSIONS = ['.xlsx', '.xls'];

    // Load conversion history on startup
    renderHistory();

    // Setup Drag and Drop events
    ['dragenter', 'dragover'].forEach(eventName => {
        dropZone.addEventListener(eventName, (e) => {
            e.preventDefault();
            e.stopPropagation();
            dropZone.classList.add('dragover');
        }, false);
    });

    ['dragleave', 'drop'].forEach(eventName => {
        dropZone.addEventListener(eventName, (e) => {
            e.preventDefault();
            e.stopPropagation();
            dropZone.classList.remove('dragover');
        }, false);
    });

    dropZone.addEventListener('drop', (e) => {
        const dt = e.dataTransfer;
        const files = dt.files;
        if (files.length > 0) {
            handleFileSelection(files[0]);
        }
    });

    // Clicking the drop zone triggers file input
    dropZone.addEventListener('click', (e) => {
        // Only click if we didn't click the browse button itself (to avoid double activation)
        if (e.target !== browseBtn) {
            fileInput.click();
        }
    });

    browseBtn.addEventListener('click', () => {
        fileInput.click();
    });

    fileInput.addEventListener('change', () => {
        if (fileInput.files.length > 0) {
            handleFileSelection(fileInput.files[0]);
        }
    });

    convertAnotherBtn.addEventListener('click', resetAppStates);

    /**
     * Verifies selected file and initiates upload process.
     * @param {File} file 
     */
    function handleFileSelection(file) {
        const filename = file.name;
        const extension = filename.slice(((filename.lastIndexOf(".") - 1) >>> 0) + 2).toLowerCase();
        
        if (!ALLOWED_EXTENSIONS.includes('.' + extension)) {
            showToast('Tipo de archivo no válido. Por favor, sube un archivo de Excel (.xlsx o .xls).');
            return;
        }

        if (file.size > 16 * 1024 * 1024) {
            showToast('El archivo supera el límite de tamaño permitido (16 MB).');
            return;
        }

        uploadFile(file);
    }

    /**
     * Uploads the file via XMLHttpRequest to track upload progress, 
     * then displays conversion state.
     * @param {File} file 
     */
    function uploadFile(file) {
        // Toggle view states
        uploadSection.classList.add('hidden');
        statusSection.classList.remove('hidden');
        historySection.classList.add('hidden');
        
        // Reset progress bar
        updateProgress(0, 'Subiendo archivo...', 'Transmitiendo archivo al servidor...');

        const formData = new FormData();
        formData.append('file', file);

        const xhr = new XMLHttpRequest();
        
        // Track upload progress
        xhr.upload.addEventListener('progress', (e) => {
            if (e.lengthComputable) {
                const percentComplete = Math.round((e.loaded / e.total) * 100);
                // When we reach 100% upload, we transition status to server conversion phase
                if (percentComplete === 100) {
                    updateProgress(100, 'Convirtiendo Excel a PDF...', 'El servidor está procesando el archivo con LibreOffice. Esto puede tardar unos segundos...');
                } else {
                    updateProgress(percentComplete, 'Subiendo archivo...', `Subido ${percentComplete}% del archivo...`);
                }
            }
        });

        // Response handler
        xhr.addEventListener('load', () => {
            let response = {};
            let isJson = true;
            try {
                response = JSON.parse(xhr.responseText);
            } catch (err) {
                isJson = false;
                console.error('Error parsing response JSON:', err, 'Response text:', xhr.responseText);
            }

            if (xhr.status >= 200 && xhr.status < 300 && isJson && response.success) {
                if (response.status === 'processing') {
                    // Start asynchronous polling
                    pollJobStatus(response.job_id, file.name);
                } else {
                    // Legacy synchronous success path
                    showResults(response, file.name);
                }
            } else {
                let errorMsg = response.error;
                if (!isJson) {
                    errorMsg = `Error al interpretar la respuesta del servidor (Código: ${xhr.status}).`;
                    if (xhr.status === 504 || xhr.status === 502) {
                        errorMsg = `El servidor proxy de la aplicación excedió el tiempo de espera (Código: ${xhr.status}).`;
                    }
                }
                handleUploadError(errorMsg || 'Ocurrió un error inesperado en el servidor.');
            }
        });

        // Connection error handler
        xhr.addEventListener('error', () => {
            handleUploadError('Error de red. No se pudo conectar con el servidor.');
        });

        // Timeout handler
        xhr.addEventListener('timeout', () => {
            handleUploadError('El tiempo de espera de la petición ha expirado.');
        });

        xhr.open('POST', '/upload', true);
        xhr.send(formData);
    }

    /**
     * Polls the status of the background conversion job.
     * @param {string} jobId 
     * @param {string} fileName 
     * @param {number} errorCount Number of consecutive network errors encountered
     */
    function pollJobStatus(jobId, fileName, errorCount = 0) {
        const xhr = new XMLHttpRequest();
        xhr.open('GET', `/status/${jobId}`, true);
        
        xhr.addEventListener('load', () => {
            let response = {};
            let isJson = true;
            try {
                response = JSON.parse(xhr.responseText);
            } catch (err) {
                isJson = false;
                console.error('Error parsing status JSON:', err, 'Response text:', xhr.responseText);
            }

            if (xhr.status === 200 && isJson) {
                if (response.status === 'processing') {
                    // Continue polling in 1.5 seconds
                    setTimeout(() => {
                        pollJobStatus(jobId, fileName, 0);
                    }, 1500);
                } else if (response.status === 'completed') {
                    showResults(response.data, fileName);
                } else if (response.status === 'failed') {
                    handleUploadError(response.error || 'La conversión falló en el servidor.');
                } else {
                    handleUploadError('Estado de conversión desconocido.');
                }
            } else {
                // If it is a 404 or other HTTP error, handle as error
                let errorMsg = response.error;
                if (!isJson) {
                    errorMsg = `Error al consultar el estado de conversión (Código: ${xhr.status}).`;
                }
                handleUploadError(errorMsg || 'Ocurrió un error inesperado al consultar el estado.');
            }
        });

        xhr.addEventListener('error', () => {
            // Retry a few times on temporary network issues
            if (errorCount < 5) {
                setTimeout(() => {
                    pollJobStatus(jobId, fileName, errorCount + 1);
                }, 2000);
            } else {
                handleUploadError('Error de conexión persistente. No se pudo obtener el estado de la conversión.');
            }
        });

        xhr.send();
    }

    /**
     * Updates progress bar and status labels.
     * @param {number} percentage 
     * @param {string} title 
     * @param {string} message 
     */
    function updateProgress(percentage, title, message) {
        progressBar.style.width = `${percentage}%`;
        statusTitle.textContent = title;
        statusMessage.textContent = message;
    }

    /**
     * Switches view to the result page, loads PDF preview, and updates local storage history.
     * @param {object} data 
     * @param {string} originalName 
     */
    function showResults(data, originalName) {
        statusSection.classList.add('hidden');
        resultSection.classList.remove('hidden');
        
        resultFileInfo.textContent = `${originalName} → PDF`;
        downloadBtn.href = data.download_url;
        
        // Load PDF preview in iframe
        pdfViewer.src = data.preview_url;

        // Save conversion record to history
        saveToHistory({
            filename: data.filename,
            displayName: originalName.rsplit('.', 1)[0] + '.pdf',
            downloadUrl: data.download_url,
            time: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
        });
    }

    /**
     * Resets visual state when conversion fails.
     * @param {string} errorText 
     */
    function handleUploadError(errorText) {
        statusSection.classList.add('hidden');
        uploadSection.classList.remove('hidden');
        renderHistory(); // restore history display if applicable
        showToast(errorText);
    }

    /**
     * Resets application views back to clean upload screen.
     */
    function resetAppStates() {
        // Clear input files
        fileInput.value = '';
        pdfViewer.src = '';
        
        // Toggle elements
        resultSection.classList.add('hidden');
        uploadSection.classList.remove('hidden');
        renderHistory();
    }

    /**
     * Saves a converted file record to local storage history (limits to last 5).
     * @param {object} item 
     */
    function saveToHistory(item) {
        let history = JSON.parse(localStorage.getItem('sheetpdf_history') || '[]');
        // Prepend and limit
        history.unshift(item);
        history = history.slice(0, 5);
        localStorage.setItem('sheetpdf_history', JSON.stringify(history));
    }

    /**
     * Renders local storage history in the recent conversions card.
     */
    function renderHistory() {
        const history = JSON.parse(localStorage.getItem('sheetpdf_history') || '[]');
        if (history.length === 0) {
            historySection.style.display = 'none';
            return;
        }

        historySection.style.display = 'block';
        historyList.innerHTML = '';

        history.forEach(item => {
            const li = document.createElement('li');
            li.className = 'history-item';
            li.innerHTML = `
                <div class="history-item-left">
                    <svg class="history-item-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                        <path d="M14 2H6C5.46957 2 4.96086 2.21071 4.58579 2.58579C4.21071 2.96086 4 3.46957 4 4V20C4 20.5304 4.21071 21.0391 4.58579 21.4142C4.96086 21.7893 5.46957 22 6 22H18C18.5304 22 19.0391 21.7893 19.4142 21.4142C19.7893 21.0391 20 20.5304 20 20V8L14 2Z"></path>
                        <path d="M14 2V8H20"></path>
                    </svg>
                    <span class="history-item-name" title="${item.displayName}">${item.displayName}</span>
                    <span class="history-item-time">${item.time}</span>
                </div>
                <div class="history-item-actions">
                    <a href="${item.downloadUrl}" class="history-btn-download">
                        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" class="icon-sm">
                            <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path>
                            <polyline points="7 10 12 15 17 10"></polyline>
                            <line x1="12" y1="15" x2="12" y2="3"></line>
                        </svg>
                        Descargar
                    </a>
                </div>
            `;
            historyList.appendChild(li);
        });
    }

    /**
     * Displays a clean toast notification in the bottom right.
     * @param {string} text 
     */
    function showToast(text) {
        // Remove existing toast if present
        const oldToast = document.querySelector('.toast');
        if (oldToast) {
            oldToast.remove();
        }

        const toast = document.createElement('div');
        toast.className = 'toast';
        toast.innerHTML = `
            <svg class="toast-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <circle cx="12" cy="12" r="10"></circle>
                <line x1="12" y1="8" x2="12" y2="12"></line>
                <line x1="12" y1="16" x2="12.01" y2="16"></line>
            </svg>
            <span>${text}</span>
        `;
        document.body.appendChild(toast);

        // Auto remove toast after 5 seconds
        setTimeout(() => {
            toast.style.opacity = '0';
            toast.style.transform = 'translateY(10px)';
            toast.style.transition = 'all 0.5s ease';
            setTimeout(() => {
                toast.remove();
            }, 500);
        }, 5000);
    }
});

// Polyfill String.prototype.rsplit for python-like behavior
if (!String.prototype.rsplit) {
    String.prototype.rsplit = function(sep, maxsplit) {
        const split = this.split(sep);
        if (maxsplit === undefined || maxsplit >= split.length) {
            return split;
        }
        return [split.slice(0, split.length - maxsplit).join(sep), ...split.slice(split.length - maxsplit)];
    };
}
