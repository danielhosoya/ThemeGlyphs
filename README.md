# ThemeGlyphs

Plugin para **Glyphs 4** que corrige la interfaz casi invisible en macOS 26/27 (Liquid Glass): la barra de pestañas con texto claro sobre fondo claro y la barra superior con iconos de bajo contraste.

## Qué hace
- **Barra de pestañas:** las tabs inactivas vuelven a ser legibles.
- **Barra superior:** título, subtítulo e iconos de herramientas en color claro.
- **Píldoras de la barra de herramientas:** fondo gris oscuro uniforme.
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

## Preferencias (Terminal, con Glyphs cerrado)
```bash
defaults write com.GeorgSeifert.Glyphs4 com.danielhosoya.ThemeGlyphs.mode -string dark   # auto | dark | light
defaults write com.GeorgSeifert.Glyphs4 com.danielhosoya.ThemeGlyphs.debug -bool true    # log en ~/Library/Logs/ThemeGlyphs.log
```

## Límites
El plugin cambia la apariencia de la ventana y toca vistas internas de AppKit (barra de tabs y toolbar), sin API pública para ello. Una actualización de macOS o de Glyphs puede romperlo; si pasa, apágalo desde el menú. No modifica el lienzo del glifo, los paneles laterales ni tus archivos de fuente.

## Licencia
MIT. El ejecutable base `Contents/MacOS/plugin` es el stub estándar de plugins Python de Glyphs (GlyphsSDK).
