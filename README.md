# SheetPDF - Conversor de Excel a PDF

![Banner de SheetPDF](static/img/og-image.png)

**SheetPDF** es una aplicación web moderna y premium construida con **Flask** que permite convertir hojas de cálculo Excel (`.xlsx`, `.xls`) a documentos PDF de manera instantánea y con excelente fidelidad visual, utilizando el motor headless de **LibreOffice**.

---

## Características Principales

*   **Conversión Directa de Alta Calidad**: Renderiza las hojas de cálculo tal y como se verían al imprimirlas (conservando celdas combinadas, fuentes, colores, márgenes y múltiples pestañas).
*   **Interfaz de Usuario Premium**: Dashboard oscuro con estética minimalista de estilo *Obsidian* y efectos de cristal (*glassmorphism*).
*   **Subida Asíncrona Inteligente**: Soporte completo para arrastrar y soltar archivos (Drag & Drop) con barra de progreso dinámica en tiempo real.
*   **Vista Previa Integrada**: Visualiza el PDF generado directamente en un iframe incrustado en el navegador antes de descargarlo.
*   **Historial de Conversiones**: Sección con acceso rápido a las descargas de archivos procesados recientemente durante tu sesión, persistido mediante `localStorage`.
*   **Seguridad y Aislamiento**: Cada conversión se ejecuta en una sandbox temporal de LibreOffice para evitar conflictos en accesos simultáneos.
*   **Auto-Limpieza**: Limpieza automática programada de archivos subidos y generados que superen los 15 minutos de antigüedad para optimizar el almacenamiento.

---

## Requisitos Previos

La aplicación requiere de las siguientes dependencias instaladas en el sistema:

*   **Python 3.10 o superior**
*   **LibreOffice** (el binario debe estar disponible en `$PATH` como `libreoffice` para permitir la conversión headless).

---

## Instalación y Configuración

Sigue estos pasos para levantar la aplicación en tu entorno local:

1.  **Clonar o situarse en el directorio del proyecto**:
    ```bash
    cd ~/excel-to-pdf
    ```

2.  **Crear y activar el entorno virtual de Python**:
    ```bash
    python3 -m venv venv
    source venv/bin/activate
    ```

3.  **Instalar dependencias**:
    ```bash
    pip install flask
    ```

4.  **Iniciar el servidor de desarrollo**:
    ```bash
    python3 app.py
    ```

La aplicación estará disponible escuchando en el puerto **8400**: [http://localhost:8400](http://localhost:8400)

---

## Ejecución de Pruebas

Para validar el correcto funcionamiento del servidor Flask, las validaciones de subida y el motor de conversión, puedes ejecutar la suite de pruebas unitarias:

```bash
./venv/bin/python test_app.py
```

---

## Configuración como Servicio de Systemd (Autostart)

Hemos incluido un script instalador automático para configurar SheetPDF como un servicio en segundo plano (daemon) de Linux, lo que garantiza que la aplicación se inicie automáticamente con el sistema y se reinicie en caso de fallos.

1.  **Hacer ejecutable el script de instalación**:
    ```bash
    chmod +x install_service.sh
    ```

2.  **Ejecutar el instalador con `sudo`**:
    ```bash
    sudo ./install_service.sh
    ```

> [!NOTE]  
> El instalador requiere privilegios `sudo` para poder escribir el archivo de servicio en `/etc/systemd/system/`. Sin embargo, el script está diseñado para detectar tu usuario original (`$SUDO_USER`) y configurará la ejecución de la aplicación bajo tus credenciales de usuario normales, evitando ejecutar la aplicación como root por seguridad.

### Comandos de administración del servicio:

*   **Verificar estado del servicio**:
    ```bash
    systemctl status excel-to-pdf
    ```
*   **Logs en tiempo real**:
    ```bash
    journalctl -u excel-to-pdf -f
    ```
*   **Detener el servicio**:
    ```bash
    sudo systemctl stop excel-to-pdf
    ```
*   **Iniciar el servicio**:
    ```bash
    sudo systemctl start excel-to-pdf
    ```

---

## Licencia

Este proyecto está distribuido bajo la licencia **MIT**. Consulta el archivo [LICENSE](LICENSE) para obtener más detalles.
