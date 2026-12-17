# encoding: utf-8
from __future__ import division, print_function, unicode_literals

###########################################################################################################
#
#	ThemeGlyphs
#
#	Arregla la barra de tabs invisible de Glyphs 4 en macOS 27 (texto claro sobre fondo claro).
#	Busca el GSMainTabBarViewController (NSTitlebarAccessoryViewController) de cada ventana,
#	fuerza un fondo y un color de texto con contraste garantizado, y vuelca la jerarquia de vistas
#	a diagnostic.log para poder ajustar el arreglo.
#
#	Reglas: solo hilo principal, sin hilos propios, todo envuelto en try/except.
#
###########################################################################################################

import os
import time
import objc
from GlyphsApp import Glyphs, UPDATEINTERFACE, VIEW_MENU
from GlyphsApp.plugins import GeneralPlugin
from AppKit import (
	NSImage, NSRectFillUsingOperation, NSCompositingOperationSourceIn, NSMakeRect, NSSegmentedControl, NSImageView,
	NSApplication, NSColor, NSAppearance, NSTextField, NSButton, NSNotificationCenter,
	NSWindowDidBecomeKeyNotification, NSAppearanceNameDarkAqua, NSAppearanceNameAqua,
)

PREF_MODE = "com.danielhosoya.ThemeGlyphs.mode"   # auto | dark | light
PREF_ENABLED = "com.danielhosoya.ThemeGlyphs.enabled"   # True por defecto
PREF_DEBUG = "com.danielhosoya.ThemeGlyphs.debug"   # True para escribir el log
LOG_PATH = os.path.expanduser("~/Library/Logs/ThemeGlyphs.log")
MODES = ["auto", "dark", "light"]

DARK_BG = (0.13, 0.13, 0.14, 1.0)
DARK_FG = (0.92, 0.92, 0.93, 1.0)
LIGHT_BG = (0.96, 0.96, 0.97, 1.0)
LIGHT_FG = (0.10, 0.10, 0.11, 1.0)


def _color(t):
	return NSColor.colorWithSRGBRed_green_blue_alpha_(*t)


class ThemeGlyphs(GeneralPlugin):

	@objc.python_method
	def settings(self):
		self.name = Glyphs.localize({
			'en': 'ThemeGlyphs',
			'es': 'ThemeGlyphs',
		})

	@objc.python_method
	def start(self):
		self._seen = {}
		self._seenTb = {}
		self._undo = {}
		try:
			from GlyphsApp.UI import MenuItem
			self._enabledItem = MenuItem("ThemeGlyphs: activado", action=self.toggleEnabled_, target=self)
			self._enabledItem.setState_(1 if self._enabled() else 0)
			Glyphs.menu[VIEW_MENU].append(self._enabledItem)
		except Exception as e:
			self._log("menu error: %r" % e)
		Glyphs.addCallback(self.update, UPDATEINTERFACE)
		NSNotificationCenter.defaultCenter().addObserver_selector_name_object_(
			self, objc.selector(self.windowDidBecomeKey_, signature=b"v@:@"),
			NSWindowDidBecomeKeyNotification, None)
		self._log("start ok, macOS UI mode=%s" % self._mode())

	@objc.python_method
	def __del__(self):
		try:
			Glyphs.removeCallback(self.update)
		except Exception:
			pass

	# ------------------------------------------------------------------ settings
	@objc.python_method
	def _mode(self):
		m = Glyphs.defaults[PREF_MODE]
		return m if m in MODES else "auto"

	@objc.python_method
	def _modeTitle(self):
		return "ThemeGlyphs: tabs = %s (clic para cambiar)" % self._mode()

	@objc.python_method
	def _enabled(self):
		v = Glyphs.defaults[PREF_ENABLED]
		return True if v is None else bool(v)

	@objc.python_method
	def _save(self, key, restore):
		if key not in self._undo:
			self._undo[key] = restore

	@objc.python_method
	def _revert(self):
		for restore in list(self._undo.values()):
			try:
				restore()
			except Exception as e:
				self._log("revert error: %r" % e)
		self._undo = {}
		self._seen = {}
		self._seenTb = {}
		self._tbSize = {}
		self._tinted = {}

	def toggleEnabled_(self, sender):
		try:
			on = not self._enabled()
			Glyphs.defaults[PREF_ENABLED] = on
			sender.setState_(1 if on else 0)
			if on:
				self._applyAll(force=True)
			else:
				self._revert()
			self._log("enabled=%s" % on)
		except Exception as e:
			self._log("toggle error: %r" % e)

	def cycleMode_(self, sender):
		try:
			m = MODES[(MODES.index(self._mode()) + 1) % len(MODES)]
			Glyphs.defaults[PREF_MODE] = m
			self._seen = {}
			self._seenTb = {}
			sender.setTitle_(self._modeTitle())
			self._applyAll(force=True)
		except Exception as e:
			self._log("cycle error: %r" % e)

	def dump_(self, sender):
		self._applyAll(force=True, dump=True)

	# ------------------------------------------------------------------ events
	@objc.python_method
	def update(self, sender):
		self._applyAll()

	def windowDidBecomeKey_(self, notification):
		try:
			self._applyWindow(notification.object())
		except Exception as e:
			self._log("key error: %r" % e)

	# ------------------------------------------------------------------ core
	@objc.python_method
	def _applyAll(self, force=False, dump=False):
		try:
			for w in NSApplication.sharedApplication().windows():
				self._applyWindow(w, force=force, dump=dump)
		except Exception as e:
			self._log("applyAll error: %r" % e)

	@objc.python_method
	def _tabBars(self, window):
		try:
			vcs = window.titlebarAccessoryViewControllers() or []
		except Exception:
			return []
		return [vc for vc in vcs if "GSMainTabBar" in vc.className()]

	@objc.python_method
	def _isDark(self, window):
		mode = self._mode()
		if mode == "dark":
			return True
		if mode == "light":
			return False
		try:
			name = window.effectiveAppearance().bestMatchFromAppearancesWithNames_(
				[NSAppearanceNameAqua, NSAppearanceNameDarkAqua])
			return name == NSAppearanceNameDarkAqua
		except Exception:
			return True

	@objc.python_method
	def _applyWindow(self, window, force=False, dump=False):
		if window is None or not self._enabled():
			return
		self._fixTitlebar(window, dump=dump)
		for vc in self._tabBars(window):
			view = vc.view()
			if view is None:
				continue
			sig = (window.windowNumber(), self._signature(view), self._isDark(window))
			if not force and self._seen.get(window.windowNumber()) == sig:
				continue
			self._seen[window.windowNumber()] = sig
			if dump or window.windowNumber() not in getattr(self, "_dumped", set()):
				self._dumped = getattr(self, "_dumped", set())
				self._dumped.add(window.windowNumber())
				self._dumpTree(window, vc)
			self._fix(view, self._isDark(window))

	@objc.python_method
	def _titlebarViews(self, window):
		frame = window.contentView().superview() if window.contentView() is not None else None
		out = []
		if frame is None:
			return out
		def walk(v, d):
			cn = v.className()
			if d <= 6 and ("Titlebar" in cn or "ToolbarView" in cn or "NSToolbar" in cn):
				out.append(v)
				return
			if d < 3:
				for s in (v.subviews() or []):
					walk(s, d + 1)
		walk(frame, 0)
		return out

	@objc.python_method
	def _fixTitlebar(self, window, dump=False):
		if not self._tabBars(window):
			return   # solo ventanas de documento de Glyphs
		wn = window.windowNumber()
		dark = self._isDark(window)
		views = self._titlebarViews(window)
		total = sum(self._signature(v) for v in views)
		if not hasattr(self, "_tbSize"):
			self._tbSize = {}
		if dump or self._tbSize.get(wn) != total:
			self._tbSize[wn] = total
			lines = ["== TITLEBAR window %s dark=%s styleMask=%s" % (wn, dark, window.styleMask())]
			def w(v, d):
				lines.append("%s%s frame=%s appearance=%s" % ("  " * d, v.className(), v.frame(), v.effectiveAppearance().name()))
				if d < 12:
					for s in (v.subviews() or []):
						w(s, d + 1)
			for v in views:
				w(v, 0)
			self._log("\n".join(lines))
		changed = self._seenTb.get(wn) != (dark, len(views)) or dump
		self._seenTb[wn] = (dark, len(views))
		bg = DARK_BG if dark else LIGHT_BG
		try:
			prev = window.appearance()
			self._save((id(window), "appearance"), lambda w=window, p=prev: w.setAppearance_(p))
			window.setAppearance_(NSAppearance.appearanceNamed_(NSAppearanceNameDarkAqua if dark else NSAppearanceNameAqua))
		except Exception as e:
			self._log("window appearance error: %r" % e)
		fg = DARK_FG if dark else LIGHT_FG
		pill = (0.24, 0.24, 0.26, 1.0) if dark else (0.88, 0.88, 0.90, 1.0)
		if not hasattr(self, "_tinted"):
			self._tinted = {}
		for v in views:
			if changed:
				try:
					v.setWantsLayer_(True)
					if v.layer() is not None:
						self._save((id(v), "bg"), lambda x=v: x.layer().setBackgroundColor_(None))
						v.layer().setBackgroundColor_(_color(bg).CGColor())
				except Exception as e:
					self._log("titlebar bg error %s: %r" % (v.className(), e))
			self._tintTree(v, fg, pill, 0)

	@objc.python_method
	def _tintImage(self, img, fg):
		size = img.size()
		out = img.copy()
		out.lockFocus()
		_color(fg).set()
		NSRectFillUsingOperation(NSMakeRect(0, 0, size.width, size.height), NSCompositingOperationSourceIn)
		out.unlockFocus()
		out.setTemplate_(False)
		return out

	@objc.python_method
	def _tintTree(self, v, fg, pill, d):
		try:
			cn = v.className()
			if isinstance(v, NSTextField):
				self._save((id(v), "text"), lambda x=v, c=v.textColor(): x.setTextColor_(c))
				v.setTextColor_(_color(fg))
			else:
				if v.respondsToSelector_(b"setContentTintColor:"):
					self._save((id(v), "tint"), lambda x=v, c=v.contentTintColor(): x.setContentTintColor_(c))
					v.setContentTintColor_(_color(fg))
				if isinstance(v, NSSegmentedControl):
					for i in range(v.segmentCount()):
						img = v.imageForSegment_(i)
						if img is not None and id(img) not in self._tinted:
							t = self._tintImage(img, fg)
							self._tinted[id(t)] = t
							self._save((id(v), "seg", i), lambda x=v, o=img, n=i: x.setImage_forSegment_(o, n))
							v.setImage_forSegment_(t, i)
				elif isinstance(v, (NSButton, NSImageView)):
					img = v.image()
					if img is not None and id(img) not in self._tinted:
						t = self._tintImage(img, fg)
						self._tinted[id(t)] = t
						self._save((id(v), "img"), lambda x=v, o=img: x.setImage_(o))
						v.setImage_(t)
			if "Platter" in cn or cn == "NSGlassEffectView":
				v.setWantsLayer_(True)
				if v.layer() is not None:
					self._save((id(v), "pill"), lambda x=v, r=v.layer().cornerRadius(): (x.layer().setBackgroundColor_(None), x.layer().setCornerRadius_(r)))
					v.layer().setBackgroundColor_(_color(pill).CGColor())
					v.layer().setCornerRadius_(v.frame().size.height / 2.0)
				if cn == "NSGlassEffectView":
					if v.respondsToSelector_(b"setTintColor:"):
						self._save((id(v), "glassTint"), lambda x=v, c=v.tintColor(): x.setTintColor_(c))
						v.setTintColor_(_color(pill))
					if v.respondsToSelector_(b"setCornerRadius:"):
						self._save((id(v), "glassRadius"), lambda x=v, r=v.cornerRadius(): x.setCornerRadius_(r))
						v.setCornerRadius_(v.frame().size.height / 2.0)
		except Exception as e:
			self._log("tint error %s: %r" % (v.className(), e))
		if d < 14:
			for s in (v.subviews() or []):
				self._tintTree(s, fg, pill, d + 1)

	@objc.python_method
	def _signature(self, view):
		n = [0]
		def walk(v):
			n[0] += 1
			for s in (v.subviews() or []):
				walk(s)
		walk(view)
		return n[0]

	@objc.python_method
	def _fix(self, view, dark):
		bg, fg = (DARK_BG, DARK_FG) if dark else (LIGHT_BG, LIGHT_FG)
		appearance = NSAppearance.appearanceNamed_(NSAppearanceNameDarkAqua if dark else NSAppearanceNameAqua)
		try:
			self._save((id(view), "tabapp"), lambda x=view, p=view.appearance(): x.setAppearance_(p))
			view.setAppearance_(appearance)
			view.setWantsLayer_(True)
			if view.layer() is not None:
				self._save((id(view), "tabbg"), lambda x=view: x.layer().setBackgroundColor_(None))
				view.layer().setBackgroundColor_(_color(bg).CGColor())
		except Exception as e:
			self._log("fix root error: %r" % e)
		def walk(v):
			try:
				if isinstance(v, NSTextField):
					self._save((id(v), "text"), lambda x=v, c=v.textColor(): x.setTextColor_(c))
					v.setTextColor_(_color(fg))
				elif isinstance(v, NSButton):
					self._save((id(v), "tint"), lambda x=v, c=v.contentTintColor(): x.setContentTintColor_(c))
					v.setContentTintColor_(_color(fg))
			except Exception as e:
				self._log("fix leaf error %s: %r" % (v.className(), e))
			for s in (v.subviews() or []):
				walk(s)
		walk(view)

	# ------------------------------------------------------------------ diagnostics
	@objc.python_method
	def _log(self, msg):
		try:
			if not Glyphs.defaults[PREF_DEBUG]:
				return
			with open(LOG_PATH, "a") as f:
				f.write("[%s] %s\n" % (time.strftime("%H:%M:%S"), msg))
		except Exception:
			pass

	@objc.python_method
	def _dumpTree(self, window, vc):
		lines = ["== window %s '%s' vc=%s" % (window.windowNumber(), window.title(), vc.className())]
		def walk(v, d):
			info = "%s%s frame=%s" % ("  " * d, v.className(), v.frame())
			try:
				if isinstance(v, NSTextField):
					info += " text=%r color=%s" % (v.stringValue(), v.textColor())
				if v.layer() is not None:
					info += " layerBG=%s" % v.layer().backgroundColor()
				info += " appearance=%s hidden=%s alpha=%s" % (
					v.effectiveAppearance().name(), v.isHidden(), v.alphaValue())
			except Exception as e:
				info += " (err %r)" % e
			lines.append(info)
			if d < 8:
				for s in (v.subviews() or []):
					walk(s, d + 1)
		walk(vc.view(), 0)
		self._log("\n".join(lines))

	@objc.python_method
	def __file__(self):
		return __file__
