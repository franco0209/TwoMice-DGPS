# TwoMice-DGPS en Windows

Se graba con Windows y se procesa en WSL2 (GNSS-SDR no tiene versión nativa para Windows).
**Estos scripts aún no se han probado en una PC con Windows.**

Necesita **dos RTL-SDR que lleguen a 1575.42 MHz y tengan bias-tee** (p. ej. dos Blog V4).
Un dongle con tuner FC0013 no sirve.

## Instalación (una vez)

1. Clone el repositorio en `C:\TwoMice-DGPS` (o descargue el ZIP desde GitHub y descomprímalo ahí).
   No incluye `data/raw` ni `data/sessions`; cópielos aparte si quiere las grabaciones o sesiones anteriores.
2. Descargue `Release.zip` de <https://github.com/rtlsdrblog/rtl-sdr-blog/releases> y ponga en
   `windows\rtl-sdr\` los `.exe` y `.dll` de la carpeta x64 (deben estar `rtl_sdr.exe`,
   `rtl_biast.exe` y `rtl_test.exe`). Si faltan, pruebe los binarios de Osmocom:
   <https://ftp.osmocom.org/binaries/windows/rtl-sdr>.
3. Con [Zadig](https://zadig.akeo.ie) instale el driver **WinUSB** en cada dongle
   (Options → List All Devices → "Bulk-In, Interface (Interface 0)").
   Si ya funcionan con SatDump o SDR++, probablemente ya está hecho.
4. En PowerShell como administrador (compruebe el nombre con `wsl --list --online`):
   ```
   wsl --install -d Ubuntu-26.04
   ```
   Debe quedar como distro por defecto (`wsl -l -v` la marca con `*`; si no, `wsl --set-default Ubuntu-26.04`).
5. Dentro de Ubuntu:
   ```
   cd /mnt/c/TwoMice-DGPS
   bash windows/instalar.sh
   ```

## Cada medición

1. Cierre SatDump, SDR++ y cualquier programa que use los dongles.
2. Doble clic en `windows\medir.bat`.
3. Al terminar se abre la app: elija la grabación en
   **"…o procesar una grabación guardada"** y pulse **Procesar**.

No use el botón "Grabar y procesar" de la app: en Windows se graba con `medir.bat`.
Para detener la app, cierre la ventana de WSL.

## Opciones

```
medir.bat -Segundos 300     grabar más tiempo (60–900)
medir.bat -Intercambiar     dongle 1 = referencia
medir.bat -SoloApp          abrir la app sin grabar
medir.bat -Distro Nombre    usar una distro que no es la de por defecto
```

## Antes de salir al campo

- Haga una prueba con `-Segundos 60`: solo comprueba grabación y copia. Para obtener posición use 180 s o más.
- Compruebe qué dongle es 0 y cuál 1 (desconecte uno y mire la lista). Si ambos tienen el mismo número
  de serie, cambie uno: `rtl_eeprom -d 1 -s 00000002` y reconéctelo.
- Espacio: 180 s ocupan ~1.5 GB en Windows, y en WSL se necesitan ~3.3 GB libres para copiar y procesar.
- Si actualiza el código en Windows (`git pull`), repita `bash windows/instalar.sh`.

## Si no encuentra satélites

Sospeche primero del bias-tee: una antena activa sin alimentar graba ruido con el tamaño correcto.
La secuencia `rtl_biast` → `rtl_sdr` solo está probada en Linux. Mida con un multímetro el voltaje
en el conector, justo después de `rtl_biast -b 1`.
