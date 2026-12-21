"""Native UI regressions, run with the Glyphs 4 CLI and --plugins ''."""
import sys
import unittest
from pathlib import Path

from AppKit import (
    NSApplication, NSBackingStoreBuffered, NSColor, NSLayoutAttributeTop,
    NSToolbar, NSView, NSWindow, NSWindowStyleMaskResizable,
    NSWindowStyleMaskTitled,
)
from Foundation import NSDate, NSBundle, NSMakeRect, NSRunLoop
from GlyphsApp import GSEditViewController, GSFont
from Quartz import CGColorEqualToColor, CGPathGetBoundingBox

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ThemeGlyphs.glyphsPlugin/Contents/Resources"))
from plugin import DARK_BG, SIDEBAR_TOP_PADDING, ThemeGlyphs, _color


class ThemeGlyphsTestTabBar(NSView):
    """A native layer-backed view with reproducible Glyphs tab geometry."""

    def leftMargin(self):
        return self.margin

    def rightMargin(self):
        return 40.0

    def representedTabViewItems(self):
        return ["First"]

    def cellFrameAtIndex_(self, index):
        return NSMakeRect(self.margin + 3, 0, 150, 31)


class SidebarThemeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        NSApplication.sharedApplication()

    def setUp(self):
        # Initialize the theme state without registering application callbacks
        # or changing any Glyphs preferences in the isolated test process.
        self.plugin = ThemeGlyphs.alloc().init()
        self.plugin._seen = {}
        self.plugin._seenTb = {}
        self.plugin._undo = {}
        self.plugin._tabMasks = {}
        self.plugin._sidebarPadding = {}
        self.plugin._sidebarColors = {}
        self.plugin._watchedTabStrips = set()
        self.plugin._layoutPending = set()
        self.plugin._toolbarBackdrops = {}
        self.addCleanup(self.plugin._revert)

    def window(self, width, height):
        window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, width, height),
            NSWindowStyleMaskTitled | NSWindowStyleMaskResizable,
            NSBackingStoreBuffered, False,
        )
        self.addCleanup(window.orderOut_, None)
        return window

    def test_tab_mask_follows_native_margins(self):
        bar = ThemeGlyphsTestTabBar.alloc().initWithFrame_(NSMakeRect(0, 0, 900, 31))
        bar.margin = 250.0
        self.plugin._paintTabStrip(bar, True)
        layer = bar.layer()
        self.assertIsNotNone(layer.mask())
        rect = CGPathGetBoundingBox(layer.mask().path())
        self.assertEqual((rect.origin.x, rect.size.width), (253, 607))

        bar.margin = 350.0
        self.plugin._paintTabStrip(bar, True)
        rect = CGPathGetBoundingBox(layer.mask().path())
        self.assertEqual((rect.origin.x, rect.size.width), (353, 507))

        bar.setFrameSize_((1000, 31))
        self.plugin._paintTabStrip(bar, False)
        rect = CGPathGetBoundingBox(layer.mask().path())
        self.assertEqual((rect.origin.x, rect.size.width), (353, 607))

        self.plugin._revert()
        self.assertIsNone(layer.mask())
        self.assertIsNone(layer.backgroundColor())
        self.assertFalse(bar.wantsLayer())

    def test_toolbar_backdrop_is_behind_controls_and_restorable(self):
        window = self.window(800, 500)
        window.setToolbar_(NSToolbar.alloc().initWithIdentifier_("ThemeGlyphsTest"))
        window.orderFront_(None)
        NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(0.1))

        views = self.plugin._titlebarViews(window)
        self.assertTrue(views)
        self.assertTrue(all(str(view.className()) == "NSToolbarView" for view in views))
        toolbar = views[0]
        self.plugin._styleToolbar(toolbar, True)
        backdrop = self.plugin._toolbarBackdrops[id(toolbar)]
        host = backdrop.superview()
        self.assertEqual(host.className(), "NSTitlebarContainerView")
        branch = toolbar
        while branch.superview() != host:
            branch = branch.superview()
        children = list(host.subviews())
        self.assertLess(children.index(backdrop), children.index(branch))
        self.assertTrue(CGColorEqualToColor(backdrop.layer().backgroundColor(), _color(DARK_BG).CGColor()))
        self.assertIsNone(backdrop.hitTest_((1, 1)))
        self.assertEqual(backdrop.frame(), toolbar.convertRect_toView_(toolbar.bounds(), host))

        # Refresh repairs a material overwritten by AppKit without creating
        # duplicate backgrounds or covering the document title.
        toolbar.layer().setBackgroundColor_(NSColor.whiteColor().CGColor())
        self.plugin._styleToolbar(toolbar, True)
        self.assertTrue(CGColorEqualToColor(toolbar.layer().backgroundColor(), _color(DARK_BG).CGColor()))
        self.assertEqual(len(self.plugin._toolbarBackdrops), 1)

        self.plugin._revert()
        self.assertIsNone(backdrop.superview())

    def test_native_sidebar_padding_background_and_seam(self):
        controller = GSEditViewController.alloc().initWithNibName_bundle_(
            "GlyphEditView26", NSBundle.bundleForClass_(GSEditViewController),
        )
        controller.setRepresentedObject_(GSFont())
        edit_view = controller.view()
        window = self.window(1000, 650)
        window.setContentView_(edit_view)
        edit_view.layoutSubtreeIfNeeded()

        sidebar = controller.leftSidebarView()
        segmented = controller.leftSidebarSegmentedControl()
        constraint = next(
            c for c in sidebar.constraints()
            if c.firstItem() == segmented and c.secondItem() == sidebar
            and c.firstAttribute() == NSLayoutAttributeTop
        )
        original_top = constraint.constant()
        original_layer = sidebar.wantsLayer()
        original_tab_background = controller.leftSidebarTabView().drawsBackground()

        self.plugin._styleSidebar(sidebar, segmented, True)
        self.assertEqual(constraint.constant(), original_top + SIDEBAR_TOP_PADDING)
        self.assertIsNotNone(sidebar.layer().backgroundColor())
        self.assertFalse(controller.leftSidebarTabView().drawsBackground())
        self.plugin._styleSidebar(sidebar, segmented, True)
        self.assertEqual(constraint.constant(), original_top + SIDEBAR_TOP_PADDING)
        constraint.setConstant_(original_top + 4)
        self.plugin._styleSidebar(sidebar, segmented, True)
        self.assertEqual(constraint.constant(), original_top + 4 + SIDEBAR_TOP_PADDING)

        # The tab strip begins at the sidebar edge and stays filled during
        # the native accessory view's small transient overlap.
        bar = ThemeGlyphsTestTabBar.alloc().initWithFrame_(NSMakeRect(0, 0, 1000, 31))
        bar.margin = sidebar.bounds().size.width + 6
        edit_view.addSubview_(bar)
        rect = self.plugin._tabStripRect(bar, sidebar)
        actual_edge = sidebar.convertRect_toView_(sidebar.bounds(), bar)
        self.assertAlmostEqual(rect.origin.x, actual_edge.origin.x + actual_edge.size.width - 0.5)
        self.plugin._paintTabStrip(bar, True, sidebar)
        self.assertEqual(CGPathGetBoundingBox(bar.layer().mask().path()), rect)

        bar.setFrameOrigin_((sidebar.bounds().size.width - 8, 0))
        self.assertEqual(self.plugin._tabStripRect(bar, sidebar).origin.x, 0)
        self.plugin._paintTabStrip(bar, True, sidebar)
        self.assertEqual(CGPathGetBoundingBox(bar.layer().mask().path()).origin.x, 0)
        was_posting = bar.postsFrameChangedNotifications()
        self.plugin._watchTabStrip(bar)
        self.assertTrue(bar.postsFrameChangedNotifications())
        bar.setFrameOrigin_((sidebar.bounds().size.width, 0))
        NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(0.05))
        self.assertFalse(self.plugin._layoutPending)

        self.plugin._revert()
        self.assertEqual(constraint.constant(), original_top + 4)
        self.assertEqual(sidebar.wantsLayer(), original_layer)
        self.assertEqual(controller.leftSidebarTabView().drawsBackground(), original_tab_background)
        self.assertEqual(bar.postsFrameChangedNotifications(), was_posting)


if __name__ == "__main__":
    unittest.main()
