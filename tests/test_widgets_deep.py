"""Deep tests for orbit/orbit/widgets.py (Loop 65/1)."""

import os
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtCore import QPointF, Qt
from PyQt5.QtGui import QPixmap
from PyQt5.QtWidgets import QApplication, QWidget

from orbit.orbit import widgets as wg

_APP = None


def _app():
    global _APP
    if QApplication.instance() is None:
        _APP = QApplication([])
    else:
        _APP = QApplication.instance()
    return _APP


class QtBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = _app()

    def render(self, widget, width=None, height=None):
        widget.resize(width or max(widget.width(), 200), height or max(widget.height(), 200))
        widget.show()
        self.app.processEvents()
        pix = QPixmap(widget.size())
        widget.render(pix)
        widget.hide()
        return pix


class RadarChartTests(QtBase):
    def setUp(self):
        self.chart = wg.RadarChart()
        self.chart._anim_timer.stop()
        self.chart._bg_timer.stop()
        self.addCleanup(self.chart.deleteLater)

    def test_categories_and_values(self):
        self.assertEqual(len(self.chart.categories), len(wg.SKILL_CATEGORIES))
        self.assertEqual(self.chart.current_values["Computer"], 0.5)
        self.assertEqual(self.chart.minimumWidth(), 280)
        self.assertEqual(self.chart.maximumWidth(), 400)

    def test_set_skill_case_insensitive_and_clamped(self):
        self.chart.set_skill("computer", 2.0)
        self.assertEqual(self.chart.target_values["Computer"], 1.0)
        self.chart.set_skill("NEWS", -1)
        self.assertEqual(self.chart.target_values["News"], 0.05)

    def test_set_skill_unknown_ignored(self):
        before = dict(self.chart.target_values)
        self.chart.set_skill("nope", 0.9)
        self.assertEqual(self.chart.target_values, before)

    def test_increment_skill(self):
        self.chart.increment_skill("security", 0.1)
        self.assertAlmostEqual(self.chart.target_values["Security"], 0.6)
        self.chart.target_values["Security"] = 0.99
        self.chart.increment_skill("security")
        self.assertEqual(self.chart.target_values["Security"], 1.0)

    def test_increment_skill_unknown_ignored(self):
        before = dict(self.chart.target_values)
        self.chart.increment_skill("ghost")
        self.assertEqual(self.chart.target_values, before)

    def test_animate_step_updates_and_stops(self):
        self.chart.target_values["Computer"] = 1.0
        self.chart._animate_step()
        self.assertGreater(self.chart.current_values["Computer"], 0.5)
        self.chart.current_values = dict(self.chart.target_values)
        with mock.patch.object(self.chart, "update") as update:
            self.chart._animate_step()
        update.assert_not_called()

    def test_paint_event_renders(self):
        self.chart.target_values["Computer"] = 1.0
        self.chart.current_values = dict(self.chart.target_values)
        pix = self.render(self.chart, 300, 300)
        self.assertFalse(pix.isNull())

    def test_gradient_offset_lambda(self):
        before = self.chart._gradient_offset
        self.chart._bg_timer.timeout.emit()
        self.assertGreater(self.chart._gradient_offset, before)


class AnimatedArcTests(QtBase):
    def setUp(self):
        self.arc = wg.AnimatedArc(28)
        self.arc._timer.stop()
        self.addCleanup(self.arc.deleteLater)

    def test_fixed_size(self):
        self.assertEqual(self.arc.width(), 28)
        self.assertEqual(self.arc.height(), 28)

    def test_pulse_growing_and_shrinking(self):
        self.arc._growing = True
        self.arc._scale = 1.14
        self.arc._pulse()
        self.assertFalse(self.arc._growing)
        self.arc._growing = False
        self.arc._scale = 1.005
        self.arc._pulse()
        self.assertTrue(self.arc._growing)
        self.assertEqual(self.arc._angle, 6)

    def test_paint_event_renders(self):
        pix = self.render(self.arc, 28, 28)
        self.assertFalse(pix.isNull())


class AnimatedOverlayTests(QtBase):
    def setUp(self):
        self.parent = QWidget()
        self.parent.resize(400, 300)
        self.overlay = wg.AnimatedOverlay(self.parent)
        self.overlay.resize(400, 300)
        self.overlay._timer.stop()
        self.addCleanup(self.overlay.deleteLater)

    def test_particles_created(self):
        self.assertEqual(len(self.overlay.particles), 60)
        particle = self.overlay._make_particle(10, 20)
        self.assertGreaterEqual(particle["r"], 0.4)
        self.assertLess(particle["r"], 2.0)

    def test_set_active_bursts_once(self):
        self.overlay.set_active(True)
        self.assertTrue(self.overlay._burst_active)
        self.assertEqual(len(self.overlay._burst_particles), 20)
        burst = list(self.overlay._burst_particles)
        self.overlay.set_active(True)
        self.assertEqual(self.overlay._burst_particles, burst)
        self.overlay.set_active(False)
        self.assertFalse(self.overlay._active)

    def test_set_mouse_pos(self):
        self.overlay.set_mouse_pos(0.2, 0.8)
        self.assertEqual(self.overlay.mouse_pos, QPointF(0.2, 0.8))

    def test_tick_active_moves_particles_and_scan(self):
        self.overlay.set_mouse_pos(0.5, 0.5)
        self.overlay.set_active(True)
        self.overlay.particles = [self.overlay._make_particle(400, 300)]
        self.overlay.particles[0].update({"x": 200.0, "y": 150.0, "vx": 0.0, "vy": 0.0})
        self.overlay._tick()
        self.assertGreater(self.overlay._scan_y, 0)
        self.assertEqual(self.overlay.particles[0]["x"], 200.0)

    def test_tick_wraps_particles_and_refills(self):
        self.overlay._active = False
        self.overlay.particles = [{"x": 0.0, "y": 0.0, "vx": -1.0, "vy": -1.0, "r": 1.0}]
        with mock.patch.object(wg.random, "random", return_value=0.0):
            self.overlay._tick()
        self.assertEqual(self.overlay._scan_y, -10)
        self.assertGreater(len(self.overlay.particles), 1)

    def test_tick_burst_decays_to_inactive(self):
        self.overlay.set_active(True)
        for bp in self.overlay._burst_particles:
            bp["life"] = 0.01
        self.overlay._tick()
        self.assertFalse(self.overlay._burst_active)
        self.assertEqual(self.overlay._burst_particles, [])

    def test_tick_clamps_velocity_and_wraps_high(self):
        self.overlay._active = False
        self.overlay.particles = [{"x": 500.0, "y": 500.0, "vx": 9.0, "vy": 9.0, "r": 1.0}]
        self.overlay._tick()
        p = self.overlay.particles[0]
        self.assertLessEqual(p["vx"], 1.0)
        self.assertLessEqual(p["x"], 400.0)

    def test_paint_event_with_burst_and_scan(self):
        self.overlay.set_active(True)
        self.overlay._scan_y = 50
        pix = self.render(self.overlay, 400, 300)
        self.assertFalse(pix.isNull())

    def test_paint_event_inactive(self):
        self.overlay._active = False
        pix = self.render(self.overlay, 400, 300)
        self.assertFalse(pix.isNull())

    def test_resize_event_follows_parent(self):
        from PyQt5.QtCore import QSize
        from PyQt5.QtGui import QResizeEvent

        self.parent.resize(500, 400)
        self.overlay.resize(10, 10)
        event = QResizeEvent(QSize(500, 400), QSize(10, 10))
        self.overlay.resizeEvent(event)
        self.assertEqual(self.overlay.geometry(), self.parent.rect())


class AgentNodeTests(QtBase):
    def setUp(self):
        self.node = wg.AgentNodeWidget("QNN", "Queen", "#ffd700")
        self.node._timer.stop()
        self.addCleanup(self.node.deleteLater)

    def test_init_and_activate_emits(self):
        seen = []
        self.node.activated.connect(seen.append)
        self.node.activate()
        self.assertTrue(self.node._active)
        self.assertEqual(seen, ["QNN"])
        self.node.deactivate()
        self.assertFalse(self.node._active)

    def test_tick_active_and_inactive(self):
        self.node.activate()
        for _ in range(15):
            self.node._tick()
        self.assertLessEqual(self.node._pulse, 1.0)
        self.assertLessEqual(len(self.node._glow_trail), 12)
        self.assertGreater(self.node._deploy_progress, 0)
        self.node._active = False
        self.node._pulse = 0.5
        self.node._tick()
        self.assertLess(self.node._pulse, 0.5)

    def test_paint_event_with_trail_and_deploy(self):
        self.node.activate()
        for _ in range(5):
            self.node._tick()
        pix = self.render(self.node, 80, 80)
        self.assertFalse(pix.isNull())

    def test_paint_event_skips_small_alpha(self):
        self.node._glow_trail = [(0.0, 0), (0.1, 30)]
        self.node._deploy_progress = 0.0
        self.node._pulse = 0.0
        pix = self.render(self.node, 80, 80)
        self.assertFalse(pix.isNull())

    def test_paint_event_draws_visible_trail(self):
        self.node._glow_trail = [(1.0, 0), (1.0, 30)]
        self.node._deploy_progress = 1.0
        self.node._pulse = 1.0
        pix = self.render(self.node, 80, 80)
        self.assertFalse(pix.isNull())

    def test_paint_event_low_pulse_no_glow(self):
        self.node._pulse = 0.05
        self.node._glow_trail = []
        pix = self.render(self.node, 80, 80)
        self.assertFalse(pix.isNull())


class AgentNetworkTests(QtBase):
    def setUp(self):
        self.net = wg.AgentNetworkWidget()
        self.net._timer.stop()
        for node in self.net.nodes:
            node._timer.stop()
        self.addCleanup(self.net.deleteLater)

    def test_nodes_created(self):
        self.assertEqual(len(self.net.nodes), len(wg.AGENT_MODES))
        qnn = next(n for n in self.net.nodes if n.label == "QNN")
        cnc = next(n for n in self.net.nodes if n.label == "CNC")
        other = next(n for n in self.net.nodes if n.label == "TAS")
        self.assertEqual(qnn.width(), 58)
        self.assertEqual(cnc.width(), 58)
        self.assertEqual(other.width(), 50)

    def test_pulse_lambda(self):
        before = self.net._pulse_phase
        self.net._timer.timeout.emit()
        self.assertGreater(self.net._pulse_phase, before)

    def test_activate_agent_unknown(self):
        self.net.activate_agent("nope")
        self.assertIsNone(self.net._active_node)

    def test_activate_agent_sequence(self):
        with mock.patch.object(wg.QTimer, "singleShot") as single:
            self.net.activate_agent("QNN")
        self.assertEqual(self.net._active_node, "QNN")
        self.assertTrue(self.net._deploying)
        self.assertEqual(len(self.net._deploy_sequence), len(self.net.nodes))
        single.assert_called_once()

    def test_start_deploy_deactivates_others_at_end(self):
        self.net._deploying = True
        self.net._active_node = "QNN"
        self.net._deploy_sequence = [0]
        self.net._deploy_idx = 1
        self.net.nodes[1]._active = True
        self.net._start_deploy()
        self.assertFalse(self.net._deploying)
        self.assertFalse(self.net.nodes[1]._active)

    def test_start_deploy_activates_target_and_reschedules(self):
        self.net._deploying = True
        self.net._active_node = "QNN"
        self.net._deploy_sequence = [1]
        self.net._deploy_idx = 0
        with mock.patch.object(wg.QTimer, "singleShot") as single:
            self.net._start_deploy()
        self.assertTrue(self.net.nodes[1]._active)
        self.assertEqual(self.net._deploy_idx, 1)
        single.assert_called_once()

    def test_start_deploy_active_node_branch(self):
        self.net._deploying = True
        self.net._active_node = "QNN"
        self.net._deploy_sequence = [0]
        self.net._deploy_idx = 0
        with mock.patch.object(wg.QTimer, "singleShot"):
            self.net._start_deploy()
        self.assertTrue(self.net.nodes[0]._active)

    def test_deactivate_all(self):
        self.net._active_node = "QNN"
        self.net.nodes[0]._active = True
        self.net.deactivate_all()
        self.assertIsNone(self.net._active_node)
        self.assertFalse(self.net.nodes[0]._active)

    def test_on_node_activated_noop(self):
        self.assertIsNone(self.net._on_node_activated("QNN"))

    def test_paint_event_without_active_node(self):
        pix = self.render(self.net, 800, 100)
        self.assertFalse(pix.isNull())

    def test_paint_event_with_active_node(self):
        self.net.resize(800, 100)
        self.net.show()
        self.app.processEvents()
        self.net._active_node = "QNN"
        self.net._deploying = False
        pix = QPixmap(self.net.size())
        self.net.render(pix)
        self.net.hide()
        self.assertFalse(pix.isNull())

    def test_paint_event_active_node_missing(self):
        self.net._active_node = "ghost"
        pix = self.render(self.net, 800, 100)
        self.assertFalse(pix.isNull())


class StatBarTests(QtBase):
    def test_update_status(self):
        bar = wg.StatBarWidget()
        bar.update_status(model="llama3", provider="ollama", status_color="#ff0000")
        self.assertEqual(bar.model_label.text(), "Model: llama3")
        self.assertEqual(bar.provider_label.text(), "Provider: ollama")
        self.assertIn("#ff0000", bar.dot.styleSheet())
        self.assertEqual(bar.maximumHeight(), 32)

    def test_defaults(self):
        bar = wg.StatBarWidget()
        self.assertEqual(bar.model_label.text(), "Model: default")
        self.assertEqual(bar.provider_label.text(), "Provider: --")


class GlassPanelTests(QtBase):
    def test_with_title_add_and_clear(self):
        panel = wg.GlassPanel("Skills", "#ff6b6b")
        self.assertEqual(panel._accent, "#ff6b6b")
        label = wg.QLabel("child")
        panel.add_widget(label)
        self.assertEqual(panel.container.count(), 1)
        panel.clear()
        self.assertEqual(panel.container.count(), 0)

    def test_without_title(self):
        panel = wg.GlassPanel()
        self.assertEqual(panel.container.count(), 0)

    def test_clear_skips_layout_items(self):
        panel = wg.GlassPanel("x")
        panel.container.addStretch()
        panel.clear()
        self.assertEqual(panel.container.count(), 0)


if __name__ == "__main__":
    unittest.main()
