# Cómo generar el instalador y publicar una actualización

Todo esto se hace **en Windows**. PyInstaller no compila para otra plataforma
que la que corre, así que desde Linux no se puede generar el `.exe`.

## Lo que hace falta una sola vez

1. **Python 3.11 o superior** — https://www.python.org/downloads/windows/
   (marcar «Add python.exe to PATH» en la primera pantalla)
2. **Inno Setup 6** — https://jrsoftware.org/isdl.php
3. **GitHub CLI** (opcional, para publicar) — https://cli.github.com

Y en `app/version.py`, poner el repositorio:

```python
REPO = "tu-usuario/Automatizacion_MEF"
```

> El repositorio tiene que ser **público**. Si fuera privado, la app
> necesitaría un token de GitHub metido adentro para bajar las
> actualizaciones, y un token repartido en cada instalación es un token
> filtrado. Si el repositorio tiene que ser privado, hay que cambiar el canal
> (una carpeta de OneDrive, por ejemplo).

## Construir

Doble clic en `empaquetar\Construir.bat`, o:

```powershell
powershell -ExecutionPolicy Bypass -File empaquetar\construir.ps1
```

> **Si dice que no encuentra Inno Setup**, no es el archivo que descargaste de
> la web: busca `ISCC.exe`, el compilador que queda *dentro* de la carpeta de
> Inno Setup al instalarlo. El script lo busca en el PATH, en el registro, en
> las carpetas de las versiones 5 a 7 y en Archivos de programa. Si aun así no
> aparece, localizalo y pasale la ruta:
>
> ```powershell
> Get-ChildItem C:\ -Filter ISCC.exe -Recurse -ErrorAction SilentlyContinue | Select FullName
> .\empaquetar\construir.ps1 -Iscc "C:\ruta\a\ISCC.exe"
> ```

Prepara el entorno, empaqueta con PyInstaller y compila el instalador. Deja:

```
dist\MefCusco\                              la app suelta, para probar
empaquetar\Salida\MefCusco-Setup-X.Y.Z.exe  el instalador
```

La versión sale de `app/version.py` y de ningún otro lado: el `.exe`, el
instalador y el nombre del archivo la toman de ahí.

## Probar antes de publicar

1. Correr `dist\MefCusco\MefCusco.exe` **sin instalar** y apretar el botón.
   Si pyarrow quedó mal empaquetado, falla acá y no en la máquina de alguien
   más.
2. Instalar con el `Setup` y verificar: acceso directo, icono, que aparezca en
   «Aplicaciones instaladas», y que el `.parquet` se escriba en
   `Documentos\MefCusco\`.

## Compilación automática (lo normal)

Desde el 2026-12-07 hay un flujo de GitHub Actions
(`.github/workflows/compilar.yml`) que compila en un runner de Windows:

| Qué haces | Qué pasa |
|---|---|
| `git push` a `main` | compila y deja el instalador como **artefacto** 30 días |
| `git tag v1.2.0 && git push origin v1.2.0` | compila y **publica la release** con el instalador |

Así no hace falta una máquina Windows a mano para producir una versión. El
flujo corre las pruebas antes de compilar, y **aborta si el tag no coincide**
con `VERSION` en `app/version.py`, que es el error fácil de cometer.

La release lleva el **SHA-256** del instalador en las notas, para poder
comprobar que el archivo no se alteró.

Para publicar la 1.2.0: subir `VERSION = "1.2.0"` en `app/version.py`, hacer
commit, y después:

```bash
git tag v1.2.0
git push origin v1.2.0
```

## Compilar a mano (si hace falta)

```powershell
gh release create v1.1.0 "empaquetar\Salida\MefCusco-Setup-1.1.0.exe" `
   --title "v1.1.0" --notes "Qué cambió"
```

La etiqueta **tiene que empezar con `v`** y coincidir con `VERSION`. El
instalador adjunto tiene que tener `setup` en el nombre: así lo busca la app.

## Cómo llega la actualización a la máquina destino

1. Al abrirse, la app consulta la última publicación del repositorio (en
   segundo plano; si no hay internet, no pasa nada y nadie se entera).
2. Si la versión publicada es mayor, aparece una franja arriba con el aviso.
3. Al aceptar, baja el instalador, **verifica que el tamaño coincida** con el
   declarado y lo ejecuta en silencio. La app se cierra sola.
4. Inno Setup reemplaza todo y vuelve a abrir la app.

El `AppId` del instalador es un GUID fijo, que es lo que hace que la versión
nueva se instale **encima** de la anterior en vez de aparecer dos veces en la
lista de aplicaciones. No cambiarlo nunca.

> Como la instalación es para todos los usuarios, **cada actualización muestra
> el cartel de UAC**. Es inevitable con una instalación en Archivos de
> programa; la alternativa sería instalar solo para el usuario actual.

## Subir de versión

Tocar `VERSION` en `app/version.py` y nada más. Usar versionado semántico:
`1.0.1` para un arreglo, `1.1.0` para algo nuevo, `2.0.0` si rompe algo.

La comparación es numérica, no alfabética: `1.10.0` es mayor que `1.9.0`.

## Qué pasa con los datos

| | Al actualizar | Al desinstalar |
|---|---|---|
| `Documentos\MefCusco\*.parquet` | se conserva | **se conserva** |
| `%APPDATA%\MefCusco\config.json` | se conserva | se conserva |
| `%LOCALAPPDATA%\MefCusco\` (CSV crudos, registro) | se conserva | se borra |

El `.parquet` nunca se toca: es del usuario y es lo que lee Power BI. Los CSV
crudos sí se borran al desinstalar, porque son caché de cientos de MB que se
vuelve a bajar del MEF cuando haga falta.

## Lo que no está probado

Nada de esta carpeta pudo probarse: se escribió desde Linux, donde no hay
PyInstaller para Windows, ni Inno Setup, ni PowerShell. **La primera
compilación hay que hacerla con tiempo**, porque es donde van a aparecer los
problemas típicos: que PyInstaller no encuentre alguna DLL de pyarrow, o que
el antivirus marque el `.exe` recién generado.

Lo que sí está probado, con pruebas automáticas que corren en cualquier
plataforma, es la lógica de cuándo actualizar y la verificación de la
descarga: `python pruebas/probar_actualizacion.py`.
