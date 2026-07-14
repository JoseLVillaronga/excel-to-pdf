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
    
    const statusTitle = document.getElementById('status-title');
    const statusMessage = document.getElementById('status-message');
    const progressBar = document.getElementById('progress-bar');
    
    const resultFileInfo = document.getElementById('result-file-info');
    const downloadBtn = document.getElementById('download-btn');
    const pdfViewer = document.getElementById('pdf-viewer');
    const convertAnotherBtn = document.getElementById('convert-another-btn');

    // Allowed extensions
    const ALLOWED_EXTENSIONS = ['.xlsx', '.xls'];

    // --- Global state for cleanup (prevents timer/XHR leaks) ---
    let activePollingTimeout = null;
    let activeXHR = null;
    let isPageUnloading = false;
    const MAX_POLLING_ATTEMPTS = 40; // ~60 seconds max polling

    // --- Cleanup on page unload: prevents orphaned timers and XHR callbacks ---
    window.addEventListener('beforeunload', () => {
        isPageUnloading = true;
        cleanupPendingRequests();
    });

    // Also clean up if user navigates via the browser's back/forward cache
    // (pageshow/pagehide events)
    window.addEventListener('pagehide', () => {
        isPageUnloading = true;
        cleanupPendingRequests();
    });

    /**
     * Cancels any pending AJAX requests and polling timers to prevent
     * memory leaks from orphaned closures.
     */
    function cleanupPendingRequests() {
        if (activePollingTimeout) {
            clearTimeout(activePollingTimeout);
            activePollingTimeout = null;
        }
        if (activeXHR) {
            try {
                activeXHR.abort();
            } catch (e) {
                // Ignore abort errors
            }
            activeXHR = null;
        }
    }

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
        // Cancel any previous pending requests before starting a new one
        cleanupPendingRequests();

        // Toggle view states
        uploadSection.classList.add('hidden');
        statusSection.classList.remove('hidden');
        
        // Reset progress bar
        updateProgress(0, 'Subiendo archivo...', 'Transmitiendo archivo al servidor...');

        const formData = new FormData();
        formData.append('file', file);

        const xhr = new XMLHttpRequest();
        activeXHR = xhr;  // Track globally for cleanup
        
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
            // If page is unloading, ignore the response to prevent use-after-free
            if (isPageUnloading) return;
            activeXHR = null;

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
            if (isPageUnloading) return;
            activeXHR = null;
            handleUploadError('Error de red. No se pudo conectar con el servidor.');
        });

        // Timeout handler
        xhr.addEventListener('timeout', () => {
            if (isPageUnloading) return;
            activeXHR = null;
            handleUploadError('El tiempo de espera de la petición ha expirado.');
        });

        xhr.open('POST', '/upload', true);
        xhr.send(formData);
    }

    /**
     * Polls the status of the background conversion job.
     * Includes a maximum attempt limit to prevent infinite polling.
     * @param {string} jobId 
     * @param {string} fileName 
     * @param {number} errorCount Number of consecutive network errors encountered
     * @param {number} totalAttempts Total number of polling attempts so far
     */
    function pollJobStatus(jobId, fileName, errorCount = 0, totalAttempts = 0) {
        // Guard: stop polling if page is unloading
        if (isPageUnloading) return;

        // Enforce maximum polling attempts to prevent infinite retry loop (memory leak prevention)
        if (totalAttempts >= MAX_POLLING_ATTEMPTS) {
            handleUploadError('La conversión está tomando demasiado tiempo. Por favor, intenta de nuevo.');
            return;
        }

        const xhr = new XMLHttpRequest();
        activeXHR = xhr;  // Track globally for cleanup
        xhr.open('GET', `/status/${jobId}`, true);
        
        xhr.addEventListener('load', () => {
            if (isPageUnloading) return;
            activeXHR = null;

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
                    activePollingTimeout = setTimeout(() => {
                        activePollingTimeout = null;
                        pollJobStatus(jobId, fileName, 0, totalAttempts + 1);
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
            if (isPageUnloading) return;
            activeXHR = null;

            // Retry a few times on temporary network issues
            if (errorCount < 5) {
                activePollingTimeout = setTimeout(() => {
                    activePollingTimeout = null;
                    pollJobStatus(jobId, fileName, errorCount + 1, totalAttempts + 1);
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
     * Cleans up previous iframe content before loading new PDF to release browser memory.
     * @param {object} data 
     * @param {string} originalName 
     */
    function showResults(data, originalName) {
        statusSection.classList.add('hidden');
        resultSection.classList.remove('hidden');
        
        resultFileInfo.textContent = `${originalName} → PDF`;
        downloadBtn.href = data.download_url;
        
        // Clean up previous iframe content before assigning new src
        // This helps the browser GC reclaim the previous PDF document and its resources
        pdfViewer.src = '';
        // Force iframe content reset for better memory release on some browsers
        try {
            if (pdfViewer.contentDocument) {
                pdfViewer.contentDocument.location.replace('about:blank');
            }
        } catch (e) {
            // Cross-origin errors on about:blank are safe to ignore
        }

        // Set new PDF source after a microtask to ensure cleanup has propagated
        requestAnimationFrame(() => {
            pdfViewer.src = data.preview_url;
        });

    }

    /**
     * Resets visual state when conversion fails.
     * @param {string} errorText 
     */
    function handleUploadError(errorText) {
        statusSection.classList.add('hidden');
        uploadSection.classList.remove('hidden');
        showToast(errorText);
    }

    /**
     * Resets application views back to clean upload screen.
     * Cleans up iframe to release PDF resources.
     */
    function resetAppStates() {
        // Cancel any pending requests/timers to prevent orphaned closures
        cleanupPendingRequests();

        // Clear input files
        fileInput.value = '';
        
        // Clean up iframe to release PDF resources from previous conversion
        pdfViewer.src = '';
        try {
            if (pdfViewer.contentDocument) {
                pdfViewer.contentDocument.location.replace('about:blank');
            }
        } catch (e) {
            // Cross-origin errors are safe to ignore
        }
        
        // Toggle elements
        resultSection.classList.add('hidden');
        uploadSection.classList.remove('hidden');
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
                if (toast.parentNode) {
                    toast.remove();
                }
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