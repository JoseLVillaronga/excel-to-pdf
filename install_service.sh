#!/bin/bash

# ==========================================================================
# SheetPDF - Installer for systemd service
# ==========================================================================

# Check if script is run with sudo/root privileges
if [ "$EUID" -ne 0 ]; then
  echo "Error: Este script debe ejecutarse con privilegios de superusuario (sudo)."
  echo "Ejecuta: sudo ./install_service.sh"
  exit 1
fi

# Detect original user who invoked sudo, falling back to current user
REAL_USER="${SUDO_USER:-$(whoami)}"
if [ "$REAL_USER" = "root" ]; then
  echo "Advertencia: El servicio se configurará para ejecutarse como root."
  echo "Se recomienda ejecutar este script usando 'sudo' desde tu usuario normal."
fi

# Determine the application directory (absolute path of the script parent directory)
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SERVICE_NAME="excel-to-pdf"
SERVICE_FILE="/etc/systemd/system/${SERVICE_NAME}.service"
GUNICORN_BIN="${APP_DIR}/venv/bin/gunicorn"

# Verify gunicorn binary exists in virtualenv
if [ ! -f "$GUNICORN_BIN" ]; then
  echo "Error: No se encontró Gunicorn en: ${GUNICORN_BIN}"
  echo "Asegúrate de tenerlo instalado en el venv: pip install gunicorn"
  exit 1
fi

echo "=========================================================="
echo "Instalando servicio systemd para SheetPDF..."
echo "- Directorio de la App: ${APP_DIR}"
echo "- Usuario ejecutor:     ${REAL_USER}"
echo "- Archivo de servicio:  ${SERVICE_FILE}"
echo "=========================================================="

# Create the systemd service file dynamically
cat <<EOF > "$SERVICE_FILE"
[Unit]
Description=Servicio Web SheetPDF (Excel a PDF)
After=network.target

[Service]
User=${REAL_USER}
WorkingDirectory=${APP_DIR}
# Gunicorn con gthread: 1 proceso, 4 hilos.
# Usar hilos (no procesos separados) es OBLIGATORIO porque el dict 'jobs'
# se almacena en memoria del proceso. Con -w 2, cada worker tiene su propio
# dict y /status/job_id falla si cae en el worker incorrecto.
# Timeout=60 da a LibreOffice 60s máximo antes de matar el worker.
# Los hilos comparten memoria (dict jobs), los procesos no.
# ThreadPoolExecutor dentro de la app tiene max_workers=3 para LibreOffice.
ExecStart=${GUNICORN_BIN} wsgi:app -b 0.0.0.0:8400 -w 1 --threads 4 --worker-class gthread --timeout 60 --access-logfile - --error-logfile -
Restart=always
RestartSec=5
Environment=PYTHONUNBUFFERED=1
Environment=FLASK_DEBUG=false

[Install]
WantedBy=multi-user.target
EOF

echo "✓ Archivo de servicio systemd creado."

# Reload systemd to recognize new service
echo "Recargando el demonio systemd..."
systemctl daemon-reload

# Enable the service to start on boot
echo "Habilitando el servicio ${SERVICE_NAME}..."
systemctl enable "${SERVICE_NAME}.service"

# Start the service now
echo "Iniciando el servicio ${SERVICE_NAME}..."
systemctl start "${SERVICE_NAME}.service"

echo ""
echo "⚠  Nota: Gunicorn usa 1 worker con 4 hilos (gthread)."
echo "   NO usar -w multi-proceso porque el job tracking está en memoria."
echo "   Si tu servidor tiene ≥4 cores, prueba --threads 8."
echo ""
echo "=========================================================="
echo "✓ ¡Servicio systemd instalado e iniciado con éxito!"
echo "=========================================================="
echo "Puedes comprobar el estado ejecutando:"
echo "  systemctl status ${SERVICE_NAME}"
echo ""
echo "Para ver los logs en tiempo real:"
echo "  journalctl -u ${SERVICE_NAME} -f"
echo "=========================================================="
EOF
