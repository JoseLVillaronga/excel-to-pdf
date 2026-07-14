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
PYTHON_BIN="${APP_DIR}/venv/bin/python"

# Verify python virtualenv executable exists
if [ ! -f "$PYTHON_BIN" ]; then
  echo "Error: No se encontró el intérprete de Python en: ${PYTHON_BIN}"
  echo "Asegúrate de haber creado el entorno virtual (venv) en el directorio del proyecto."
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
ExecStart=${PYTHON_BIN} app.py
Restart=always
RestartSec=5
Environment=PYTHONUNBUFFERED=1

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
