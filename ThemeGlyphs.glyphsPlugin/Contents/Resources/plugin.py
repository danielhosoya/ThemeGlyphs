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
from Quartz import CAShapeLayer, CATransaction, CGPathCreateWithRect, CGColorEqualToColor
from GlyphsApp import Glyphs, GSEditViewController, UPDATEINTERFACE, VIEW_MENU
from GlyphsApp.plugins import GeneralPlugin
from AppKit import (
	NSImage, NSRectFillUsingOperation, NSCompositingOperationSourceIn, NSMakeRect, NSSegmentedControl, NSImageView,
	NSApplication, NSColor, NSAppearance, NSTextField, NSButton, NSNotificationCenter,
	NSWindowDidBecomeKeyNotification, NSAppearanceNameDarkAqua, NSAppearanceNameAqua,
	NSLayoutAttributeTop, NSScrollView, NSTabView, NSTableView, NSCollectionView,
	NSViewFrameDidChangeNotification, NSView, NSViewWidthSizable, NSViewMinYMargin, NSWindowBelow,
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
SIDEBAR_TOP_PADDING = 7.0


def _color(t):
	return NSColor.colorWithSRGBRed_green_blue_alpha_(*t)


class DHThemeToolbarBackdrop(NSView):
	"""A non-interactive background below native toolbar controls."""
	def hitTest_(self, point):
		return None

	def acceptsFirstResponder(self):
		return False

	def isAccessibilityElement(self):
		return False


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
		self._tabMasks = {}
		self._sidebarPadding = {}
		self._sidebarColors = {}
		self._watchedTabStrips = set()
		self._layoutPending = set()
		self._toolbarBackdrops = {}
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
		self._tabMasks = {}
		self._sidebarPadding = {}
		self._sidebarColors = {}
		self._watchedTabStrips = set()
		self._layoutPending = set()
		self._toolbarBackdrops = {}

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
		dark = self._isDark(window)
		sidebar = self._fixSidebar(window, dark)
		for vc in self._tabBars(window):
			view = vc.view()
			if view is None:
				continue
			sig = (window.windowNumber(), self._signature(view), self._isDark(window))
			# The tab bar's margins change as the native sidebar is opened or
			# resized, even when the number of subviews stays the same.
			self._watchTabStrip(view)
			self._paintTabStrip(view, dark, sidebar)
			if not force and self._seen.get(window.windowNumber()) == sig:
				continue
			self._seen[window.windowNumber()] = sig
			if dump or window.windowNumber() not in getattr(self, "_dumped", set()):
				self._dumped = getattr(self, "_dumped", set())
				self._dumped.add(window.windowNumber())
				self._dumpTree(window, vc)
			self._fix(view, self._isDark(window))

	@objc.python_method
	def _watchTabStrip(self, view):
		key = id(view)
		if key in self._watchedTabStrips:
			return
		self._watchedTabStrips.add(key)
		wasPosting = view.postsFrameChangedNotifications()
		view.setPostsFrameChangedNotifications_(True)
		NSNotificationCenter.defaultCenter().addObserver_selector_name_object_(
			self, "tabStripFrameChanged:", NSViewFrameDidChangeNotification, view)
		def restore():
			NSNotificationCenter.defaultCenter().removeObserver_name_object_(
				self, NSViewFrameDidChangeNotification, view)
			view.setPostsFrameChangedNotifications_(wasPosting)
		self._save((key, "tabStripFrameNotification"), restore)

	def tabStripFrameChanged_(self, notification):
		window = notification.object().window()
		if not self._enabled() or window is None or window.windowNumber() in self._layoutPending:
			return
		self._layoutPending.add(window.windowNumber())
		# Its accessory view may still be moving when the notification fires.
		# Defer to the end of this layout pass so mask coordinates are current.
		self.performSelector_withObject_afterDelay_("refreshTabStripWindow:", window, 0)

	def refreshTabStripWindow_(self, window):
		self._layoutPending.discard(window.windowNumber())
		if self._enabled():
			self._applyWindow(window)

	@objc.python_method
	def _fixSidebar(self, window, dark):
		try:
			controller = window.windowController()
			if controller is None or not controller.respondsToSelector_(b"documentFont"):
				return None
			font = controller.documentFont()
			tab = font.currentTab if font is not None else None
			if not isinstance(tab, GSEditViewController):
				return None
			sidebar = tab.leftSidebarView()
			if (sidebar is None or sidebar.window() != window or sidebar.isHiddenOrHasHiddenAncestor()
					or sidebar.bounds().size.width <= 1):
				return None
			self._styleSidebar(sidebar, tab.leftSidebarSegmentedControl(), dark)
			return sidebar
		except Exception as e:
			self._log("sidebar error: %r" % e)
			return None

	@objc.python_method
	def _padSidebar(self, sidebar, segmented):
		if segmented is None:
			return
		for constraint in sidebar.constraints():
			if (constraint.firstItem() != segmented or constraint.secondItem() != sidebar or
					constraint.firstAttribute() != NSLayoutAttributeTop or
					constraint.secondAttribute() != NSLayoutAttributeTop):
				continue
			key = id(constraint)
			previous = self._sidebarPadding.get(key)
			base = constraint.constant()
			if previous is not None and abs(base - previous[1]) < .001:
				return
			# Glyphs updates this native constraint when the toolbar height
			# changes; retain the latest native value before adding our padding.
			self._sidebarPadding[key] = (base, base + SIDEBAR_TOP_PADDING)
			self._save((key, "sidebarPadding"), lambda c=constraint, k=key: c.setConstant_(self._sidebarPadding[k][0]))
			constraint.setConstant_(base + SIDEBAR_TOP_PADDING)
			return

	@objc.python_method
	def _styleSidebar(self, sidebar, segmented, dark):
		color = _color(DARK_BG if dark else LIGHT_BG)
		key = id(sidebar)
		if self._sidebarColors.get(key) != dark:
			appearance = NSAppearance.appearanceNamed_(NSAppearanceNameDarkAqua if dark else NSAppearanceNameAqua)
			self._save((key, "sidebarAppearance"), lambda x=sidebar, p=sidebar.appearance(): x.setAppearance_(p))
			sidebar.setAppearance_(appearance)
			self._save((key, "sidebarLayer"), lambda x=sidebar, p=sidebar.wantsLayer(): x.setWantsLayer_(p))
			sidebar.setWantsLayer_(True)
			layer = sidebar.layer()
			if layer is not None:
				self._save((key, "sidebarColor"), lambda x=layer, c=layer.backgroundColor(): x.setBackgroundColor_(c))
				layer.setBackgroundColor_(color.CGColor())
			self._sidebarColors[key] = dark
		self._padSidebar(sidebar, segmented)
		# The native sidebar tab views are loaded lazily. Let their backgrounds
		# reveal the opaque sidebar without altering selection or glyph colors.
		def walk(view):
			key = id(view)
			if self._sidebarColors.get(key) != dark:
				if isinstance(view, (NSScrollView, NSTabView)):
					self._save((key, "sidebarDrawsBackground"), lambda x=view, p=view.drawsBackground(): x.setDrawsBackground_(p))
					view.setDrawsBackground_(False)
				elif isinstance(view, NSTableView):
					self._save((key, "sidebarTableColor"), lambda x=view, p=view.backgroundColor(): x.setBackgroundColor_(p))
					view.setBackgroundColor_(color)
				elif isinstance(view, NSCollectionView):
					self._save((key, "sidebarCollectionColor"), lambda x=view, p=view.backgroundColors(): x.setBackgroundColors_(p))
					view.setBackgroundColors_([color])
				elif view.respondsToSelector_(b"setDrawBackground:") and view.respondsToSelector_(b"drawBackground"):
					self._save((key, "sidebarDrawBackground"), lambda x=view, p=view.drawBackground(): x.setDrawBackground_(p))
					view.setDrawBackground_(False)
				else:
					for subview in view.subviews() or []:
						walk(subview)
					return
				self._sidebarColors[key] = dark
			# Rows and glyph cells keep their native rendering. They can number
			# in the thousands, so stop at the collection/table itself.
			if (isinstance(view, (NSTableView, NSCollectionView)) or
					view.respondsToSelector_(b"setDrawBackground:")):
				return
			for subview in view.subviews() or []:
				walk(subview)
		for subview in sidebar.subviews() or []:
			walk(subview)

	@objc.python_method
	def _titlebarViews(self, window):
		frame = window.contentView().superview() if window.contentView() is not None else None
		out = []
		if frame is None:
			return out
		def walk(v, d):
			# The enclosing NSTitlebarContainerView covers both the toolbar and
			# the Edit View sidebar's segmented control. Never paint that container.
			if v.className() == "NSToolbarView":
				out.append(v)
				return
			if d < 8:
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
		fg = DARK_FG if dark else LIGHT_FG
		pill = (0.24, 0.24, 0.26, 1.0) if dark else (0.88, 0.88, 0.90, 1.0)
		if not hasattr(self, "_tinted"):
			self._tinted = {}
		for v in views:
			self._styleToolbar(v, dark)
			self._tintTree(v, fg, pill, 0)

	@objc.python_method
	def _styleToolbar(self, toolbar, dark):
		try:
			key = id(toolbar)
			appearance = NSAppearance.appearanceNamed_(NSAppearanceNameDarkAqua if dark else NSAppearanceNameAqua)
			color = _color(DARK_BG if dark else LIGHT_BG).CGColor()
			self._save((key, "toolbarAppearance"), lambda x=toolbar, p=toolbar.appearance(): x.setAppearance_(p))
			if toolbar.appearance() != appearance:
				toolbar.setAppearance_(appearance)
			self._save((key, "toolbarLayer"), lambda x=toolbar, p=toolbar.wantsLayer(): x.setWantsLayer_(p))
			if not toolbar.wantsLayer():
				toolbar.setWantsLayer_(True)
			layer = toolbar.layer()
			if layer is not None:
				self._save((key, "toolbarColor", id(layer)), lambda x=layer, c=layer.backgroundColor(): x.setBackgroundColor_(c))
				background = layer.backgroundColor()
				if background is None or not CGColorEqualToColor(background, color):
					layer.setBackgroundColor_(color)
			# Restore the old titlebar background treatment, but restrict it to
			# the toolbar's band. Keep the background behind the entire native
			# titlebar content (including the title, which AppKit may draw into
			# its own backing surface). Leave the lower sidebar/tab row clear.
			branch = toolbar
			host = toolbar.superview()
			while host is not None and host.className() != "NSTitlebarContainerView":
				branch, host = host, host.superview()
			if host is None:
				branch, host = toolbar, toolbar.superview()
			if host is None:
				return
			rect = toolbar.convertRect_toView_(toolbar.bounds(), host)
			backdrop = self._toolbarBackdrops.get(key)
			if backdrop is None:
				backdrop = DHThemeToolbarBackdrop.alloc().initWithFrame_(rect)
				backdrop.setAutoresizingMask_(NSViewWidthSizable | NSViewMinYMargin)
				backdrop.setWantsLayer_(True)
				self._toolbarBackdrops[key] = backdrop
				self._save((key, "toolbarBackdrop"), lambda x=backdrop: x.removeFromSuperview())
			children = list(host.subviews())
			if backdrop.superview() != host or children.index(backdrop) >= children.index(branch):
				host.addSubview_positioned_relativeTo_(backdrop, NSWindowBelow, branch)
			if backdrop.frame() != rect:
				backdrop.setFrame_(rect)
			background = backdrop.layer().backgroundColor()
			if background is None or not CGColorEqualToColor(background, color):
				backdrop.layer().setBackgroundColor_(color)
		except Exception as e:
			self._log("toolbar background error: %r" % e)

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
	def _tabStripRect(self, view, sidebar=None):
		# GSTabBarControl spans the window. Its first tab begins after the
		# native left sidebar (when open), so the unused left area must stay
		# transparent even when ThemeGlyphs forces a background on the tabs.
		if not view.respondsToSelector_(b"leftMargin") or not view.respondsToSelector_(b"cellFrameAtIndex:"):
			return None
		bounds = view.bounds()
		if not view.representedTabViewItems():
			return None
		first = view.cellFrameAtIndex_(0)
		left = max(float(view.leftMargin()), float(first.origin.x) - float(bounds.origin.x), 0)
		if sidebar is not None and sidebar.window() == view.window():
			# Paint from the exact right edge of the sidebar, including the
			# gap before the first tab. Do not cover the segmented control.
			frame = sidebar.convertRect_toView_(sidebar.bounds(), view)
			edge = frame.origin.x + frame.size.width - bounds.origin.x
			# The native accessory can sit up to a few points inside the sidebar
			# while it is repositioning. Its small boundary overlap is well clear
			# of the centered segmented control and must remain the theme color.
			left = 0 if edge <= 10 else edge - 0.5
		right = float(bounds.size.width) - max(0, float(view.rightMargin()))
		if first.size.width <= 0 or right <= left or bounds.size.height <= 0:
			return None
		return NSMakeRect(left, 0, right - left, bounds.size.height)

	@objc.python_method
	def _paintTabStrip(self, view, dark, sidebar=None):
		try:
			key = id(view)
			entry = self._tabMasks.get(key)
			rect = self._tabStripRect(view, sidebar)
			if rect is None:
				if entry is not None:
					layer, mask, _, _ = entry
					if layer.mask() is mask:
						layer.setBackgroundColor_(None)
						self._tabMasks[key] = (layer, mask, None, None)
				return
			if entry is None or entry[0] is not view.layer():
				wasLayerBacked = view.wantsLayer()
				self._save((key, "tabLayer"), lambda x=view, p=wasLayerBacked: x.setWantsLayer_(p))
				view.setWantsLayer_(True)
				layer = view.layer()
				# Leave a native mask alone. Local appearance still fixes the
				# tab colors and no opaque background is introduced in that case.
				if layer is None or layer.mask() is not None:
					view.setWantsLayer_(wasLayerBacked)
					return
				mask = CAShapeLayer.layer()
				self._save((key, "tabMask", id(layer)), lambda x=layer: x.setMask_(None))
				self._save((key, "tabBg", id(layer)), lambda x=layer, c=layer.backgroundColor(): x.setBackgroundColor_(c))
				layer.setMask_(mask)
				entry = (layer, mask, None, None)
			layer, mask, previous, previousDark = entry
			if layer.mask() is not mask:
				return
			if rect != previous or dark != previousDark:
				CATransaction.begin()
				try:
					CATransaction.setDisableActions_(True)
					if rect != previous:
						mask.setFrame_(layer.bounds())
						mask.setPath_(CGPathCreateWithRect(rect, None))
					if dark != previousDark:
						layer.setBackgroundColor_(_color(DARK_BG if dark else LIGHT_BG).CGColor())
				finally:
					CATransaction.commit()
			self._tabMasks[key] = (layer, mask, rect, dark)
		except Exception as e:
			self._log("tab strip error: %r" % e)

	@objc.python_method
	def _fix(self, view, dark):
		fg = DARK_FG if dark else LIGHT_FG
		appearance = NSAppearance.appearanceNamed_(NSAppearanceNameDarkAqua if dark else NSAppearanceNameAqua)
		try:
			self._save((id(view), "tabapp"), lambda x=view, p=view.appearance(): x.setAppearance_(p))
			view.setAppearance_(appearance)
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
