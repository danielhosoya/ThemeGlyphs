# ThemeGlyphs

Plugin para **Glyphs 4** que corrige la interfaz casi invisible en macOS 26/27 (Liquid Glass): la barra de pestañas con texto claro sobre fondo claro y la barra superior con iconos de bajo contraste.

## Qué hace
- **Barra de pestañas:** las tabs inactivas vuelven a ser legibles.
- **Barra superior:** título, subtítulo e iconos de herramientas en color claro.
- **Píldoras de la barra de herramientas:** fondo gris oscuro uniforme.
- **Selector de la barra lateral:** desde 0.1.1, el fondo opaco se limita a la barra de herramientas y al área de pestañas para conservar visibles Glyphs, Shapes y Axes.
- **Sidebar uniforme (0.1.2):** fondo opaco del mismo color que la barra superior, 7 pt de espacio sobre el selector y el espacio entre la sidebar y las pestañas cubierto con el mismo color.
- **Topbar uniforme (0.1.3):** se conserva el fondo oscuro del toolbar al reconstruir las ventanas o cambiar de documento.
- Interruptor en el menú **View > ThemeGlyphs: activado**. Al apagarlo, Glyphs vuelve a su aspecto original sin reiniciar.

## Requisitos
Glyphs 4 (probado en 4.1.1, build 4108) y macOS 26 o 27, Apple Silicon o Intel.

## Instalación
1. Descarga `ThemeGlyphs.zip` desde [Releases](../../releases) y descomprímelo.
2. Doble clic en `ThemeGlyphs.glyphsPlugin`, acepta la instalación y reinicia Glyphs.

Instalación manual: copia `ThemeGlyphs.glyphsPlugin` a `~/Library/Application Support/Glyphs 4/Plugins/` y reinicia Glyphs.

Si macOS bloquea el plugin por venir de internet:

```bash
xattr -dr com.apple.quarantine "$HOME/Library/Application Support/Glyphs 4/Plugins/ThemeGlyphs.glyphsPlugin"
```

Instrucciones completas en [docs/ThemeGlyphs-Instrucciones.pdf](docs/ThemeGlyphs-Instrucciones.pdf).

## Límites
El plugin cambia la apariencia de la ventana y toca vistas internas de AppKit (barra de tabs y toolbar), sin API pública para ello. Una actualización de macOS o de Glyphs puede romperlo; si pasa, apágalo desde el menú. La personalización de la sidebar se limita a su fondo y espaciado. No modifica el lienzo del glifo ni tus archivos de fuente.

## Pruebas nativas

Con el CLI de Glyphs 4 instalado, ejecuta desde la raíz del repositorio:

```bash
glyphs run -a '/Applications/Glyphs 4.app' --plugins '' tests/test_sidebar_theme.py
```

Las pruebas comprueban el fondo, el selector, el redimensionado y la restauración del tema en un proceso aislado.

## Licencia
MIT. El ejecutable base `Contents/MacOS/plugin` es el stub estándar de plugins Python de Glyphs (GlyphsSDK).
