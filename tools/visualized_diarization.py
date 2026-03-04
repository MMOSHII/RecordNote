import sys
import json
import argparse
import soundfile as sf
import sounddevice as sd
import pyqtgraph as pg
from PyQt6 import QtWidgets, QtCore, QtGui


class SegmentItem(QtWidgets.QGraphicsRectItem):
    """Timeline segment with tooltip metadata."""
    def __init__(self, start, end, y, height, speaker, color):
        super().__init__(start, y - height / 2, max(0.001, end - start), height)
        self.start = start
        self.end = end
        self.speaker = speaker
        self.setBrush(pg.mkBrush(color))
        self.setPen(pg.mkPen(color, width=1))
        self.setToolTip(
            f"Speaker: {speaker}\n"
            f"Start: {start:.2f}s\n"
            f"End: {end:.2f}s\n"
            f"Duration: {end - start:.2f}s"
        )


class MinimalSpeakerTimeline(QtWidgets.QMainWindow):
    def __init__(self, audio_path, json_path):
        super().__init__()

        # Playback state
        self.current_frame = 0
        self.is_playing = False
        self.stream = None
        self.playback_rate = 1.0

        # Data state
        self.audio = None
        self.sample_rate = 0
        self.duration = 0.0
        self.channels = 1
        self.merged = []
        self.speakers = []
        self.speaker_to_y = {}
        self.segment_items = []
        self.speaker_visible = {}

        # Colors
        self.palette = [
            "#4F8EF7", "#5AC8A8", "#F5A65B", "#E57373",
            "#9575CD", "#64B5F6", "#81C784", "#FFD54F"
        ]

        # Load + UI
        self.load_data(audio_path, json_path)
        self.init_ui()
        self.populate_segments()
        self.update_time_label()

        # Timer for playhead/UI refresh
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.update_playhead)
        self.timer.start(30)

    # -------------------------
    # Data
    # -------------------------
    def load_data(self, audio_path, json_path):
        # Load diarization JSON
        with open(json_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        self.merged = [(float(d["start"]), float(d["end"]), str(d["speaker"])) for d in data]
        self.speakers = sorted(set(seg[2] for seg in self.merged))
        self.speaker_to_y = {spk: i for i, spk in enumerate(self.speakers)}
        self.speaker_visible = {spk: True for spk in self.speakers}

        # Load audio
        self.audio, self.sample_rate = sf.read(audio_path, dtype="float32", always_2d=True)
        self.duration = len(self.audio) / self.sample_rate
        self.channels = self.audio.shape[1]

    # -------------------------
    # UI
    # -------------------------
    def init_ui(self):
        self.setWindowTitle("Speaker Timeline")
        self.resize(1200, 620)

        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        root = QtWidgets.QVBoxLayout(central)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        # Top controls
        controls = QtWidgets.QHBoxLayout()
        controls.setSpacing(8)

        self.btn_play = QtWidgets.QPushButton("▶ Play")
        self.btn_play.setShortcut(QtGui.QKeySequence("Space"))
        self.btn_play.clicked.connect(self.toggle)

        self.btn_stop = QtWidgets.QPushButton("■ Stop")
        self.btn_stop.clicked.connect(self.stop)

        self.btn_reset_zoom = QtWidgets.QPushButton("Reset Zoom")
        self.btn_reset_zoom.clicked.connect(self.reset_zoom)

        self.speed_box = QtWidgets.QComboBox()
        self.speed_box.addItems(["0.5x", "0.75x", "1.0x", "1.25x", "1.5x", "2.0x"])
        self.speed_box.setCurrentText("1.0x")
        self.speed_box.currentTextChanged.connect(self.on_speed_changed)

        self.time_label = QtWidgets.QLabel("00:00 / 00:00")
        self.time_label.setStyleSheet("font-weight: 600; color: #444;")

        controls.addWidget(self.btn_play)
        controls.addWidget(self.btn_stop)
        controls.addWidget(QtWidgets.QLabel("Speed:"))
        controls.addWidget(self.speed_box)
        controls.addWidget(self.btn_reset_zoom)
        controls.addStretch(1)
        controls.addWidget(self.time_label)
        root.addLayout(controls)

        # Middle split: timeline + speaker panel
        split = QtWidgets.QHBoxLayout()
        split.setSpacing(10)

        # Timeline
        self.timeline = pg.PlotWidget()
        self.timeline.setLabel("bottom", "Time", units="s")
        self.timeline.setYRange(-1, max(1, len(self.speakers)))
        self.timeline.setXRange(0, max(1, self.duration), padding=0)
        self.timeline.showGrid(x=True, y=False, alpha=0.2)
        self.timeline.setMouseEnabled(x=True, y=False)
        self.timeline.setMenuEnabled(False)
        self.timeline.getViewBox().setLimits(xMin=0, xMax=self.duration + 0.001)

        # Better axis labels
        ticks = [(self.speaker_to_y[s], f"Speaker {s}") for s in self.speakers]
        left_axis = self.timeline.getAxis("left")
        left_axis.setTicks([ticks])
        left_axis.setTextPen("#555")

        self.playhead = pg.InfiniteLine(
            angle=90, movable=False, pen=pg.mkPen("#111111", width=2)
        )
        self.timeline.addItem(self.playhead)

        self.timeline.scene().sigMouseClicked.connect(self.mouse_clicked)

        # Speaker filter panel
        panel = QtWidgets.QGroupBox("Speakers")
        panel_layout = QtWidgets.QVBoxLayout(panel)
        panel_layout.setContentsMargins(8, 8, 8, 8)
        panel_layout.setSpacing(4)

        self.speaker_checks = {}
        for i, spk in enumerate(self.speakers):
            cb = QtWidgets.QCheckBox(f"Speaker {spk}")
            cb.setChecked(True)
            cb.stateChanged.connect(self.apply_speaker_visibility)
            cb.setStyleSheet(f"QCheckBox {{ color: {self.palette[i % len(self.palette)]}; }}")
            self.speaker_checks[spk] = cb
            panel_layout.addWidget(cb)
        panel_layout.addStretch(1)

        split.addWidget(self.timeline, 1)
        split.addWidget(panel, 0)
        root.addLayout(split, 1)

        # Seek slider
        self.seek_slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.seek_slider.setRange(0, 10000)
        self.seek_slider.sliderPressed.connect(self.on_slider_pressed)
        self.seek_slider.sliderReleased.connect(self.on_slider_released)
        self.seek_slider.sliderMoved.connect(self.on_slider_moved)
        self.user_scrubbing = False
        self.was_playing_before_scrub = False
        root.addWidget(self.seek_slider)

        # Status bar
        self.statusBar().showMessage(
            "Space: Play/Pause | Left click timeline to seek | ←/→: ±2s | Shift+←/→: ±10s"
        )

        # Styling
        self.setStyleSheet("""
            QMainWindow { background: #f7f8fb; }
            QPushButton {
                background: white; border: 1px solid #d8dbe2; border-radius: 8px;
                padding: 6px 10px;
            }
            QPushButton:hover { background: #f1f4fb; }
            QComboBox {
                background: white; border: 1px solid #d8dbe2; border-radius: 8px; padding: 4px 8px;
            }
            QGroupBox {
                border: 1px solid #d8dbe2; border-radius: 8px; margin-top: 6px;
                background: white;
            }
            QGroupBox::title { subcontrol-origin: margin; left: 8px; padding: 0 4px; }
        """)

    def populate_segments(self):
        for item in self.segment_items:
            self.timeline.removeItem(item)
        self.segment_items.clear()

        h = 0.65
        for start, end, speaker in self.merged:
            y = self.speaker_to_y[speaker]
            color = self.palette[y % len(self.palette)]
            item = SegmentItem(start, end, y, h, speaker, color)
            item.setVisible(self.speaker_visible.get(speaker, True))
            self.timeline.addItem(item)
            self.segment_items.append(item)

    # -------------------------
    # Audio
    # -------------------------
    def audio_callback(self, outdata, frames, time_info, status):
        # Adjust logical frame step by playback_rate
        step = max(1, int(frames * self.playback_rate))
        chunk = self.audio[self.current_frame:self.current_frame + step]

        if len(chunk) == 0:
            outdata[:] = 0
            raise sd.CallbackStop()

        # Fit to output frame count (simple nearest sampling for speed)
        if len(chunk) < frames:
            out = chunk
            if len(out) < frames:
                pad = frames - len(out)
                out = self._pad_chunk(out, pad)
            outdata[:] = out[:frames]
            self.current_frame += len(chunk)
            raise sd.CallbackStop()
        else:
            outdata[:] = chunk[:frames]
            self.current_frame += step

    def _pad_chunk(self, chunk, pad):
        zeros = pg.np.zeros((pad, self.channels), dtype=chunk.dtype)
        return pg.np.vstack([chunk, zeros])

    def play(self):
        if self.is_playing:
            return
        if self.current_frame >= len(self.audio):
            self.seek(0.0)

        self.stream = sd.OutputStream(
            samplerate=self.sample_rate,
            channels=self.channels,
            callback=self.audio_callback,
            blocksize=1024,
        )
        self.stream.start()
        self.is_playing = True
        self.btn_play.setText("⏸ Pause")

    def pause(self):
        if self.stream:
            self.stream.stop()
            self.stream.close()
            self.stream = None
        self.is_playing = False
        self.btn_play.setText("▶ Play")

    def stop(self):
        self.pause()
        self.seek(0.0)

    def toggle(self):
        if self.is_playing:
            self.pause()
        else:
            self.play()

    def seek(self, seconds):
        seconds = max(0.0, min(float(seconds), self.duration))
        self.current_frame = int(seconds * self.sample_rate)
        self.playhead.setValue(seconds)
        self.update_time_label()
        self.update_slider_from_time(seconds)

    # -------------------------
    # UI interaction
    # -------------------------
    def update_playhead(self):
        if self.is_playing:
            current_time = self.current_frame / self.sample_rate
            if current_time >= self.duration:
                self.pause()
                self.seek(self.duration)
                return
            self.playhead.setValue(current_time)
            self.update_time_label()
            if not self.user_scrubbing:
                self.update_slider_from_time(current_time)

    def mouse_clicked(self, event):
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            pos = event.scenePos()
            mouse_point = self.timeline.plotItem.vb.mapSceneToView(pos)
            seek_time = mouse_point.x()
            if 0 <= seek_time <= self.duration:
                was_playing = self.is_playing
                self.pause()
                self.seek(seek_time)
                if was_playing:
                    self.play()

    def on_slider_pressed(self):
        self.user_scrubbing = True
        self.was_playing_before_scrub = self.is_playing
        self.pause()

    def on_slider_moved(self, value):
        sec = (value / 10000.0) * self.duration if self.duration > 0 else 0
        self.playhead.setValue(sec)
        self.time_label.setText(f"{self.format_time(sec)} / {self.format_time(self.duration)}")

    def on_slider_released(self):
        value = self.seek_slider.value()
        sec = (value / 10000.0) * self.duration if self.duration > 0 else 0
        self.seek(sec)
        self.user_scrubbing = False
        if self.was_playing_before_scrub:
            self.play()

    def update_slider_from_time(self, sec):
        if self.duration <= 0:
            self.seek_slider.setValue(0)
            return
        v = int((sec / self.duration) * 10000)
        self.seek_slider.blockSignals(True)
        self.seek_slider.setValue(max(0, min(10000, v)))
        self.seek_slider.blockSignals(False)

    def on_speed_changed(self, text):
        try:
            self.playback_rate = float(text.replace("x", ""))
        except Exception:
            self.playback_rate = 1.0

    def apply_speaker_visibility(self):
        for spk, cb in self.speaker_checks.items():
            self.speaker_visible[spk] = cb.isChecked()
        for item in self.segment_items:
            item.setVisible(self.speaker_visible.get(item.speaker, True))

    def reset_zoom(self):
        self.timeline.setXRange(0, max(1, self.duration), padding=0)

    def update_time_label(self):
        current_time = self.current_frame / self.sample_rate if self.sample_rate else 0.0
        self.time_label.setText(f"{self.format_time(current_time)} / {self.format_time(self.duration)}")

    @staticmethod
    def format_time(sec):
        sec = max(0, int(sec))
        m, s = divmod(sec, 60)
        h, m = divmod(m, 60)
        if h > 0:
            return f"{h:02d}:{m:02d}:{s:02d}"
        return f"{m:02d}:{s:02d}"

    # -------------------------
    # Keyboard
    # -------------------------
    def keyPressEvent(self, event):
        key = event.key()
        mods = event.modifiers()

        if key == QtCore.Qt.Key.Key_Space:
            self.toggle()
            return

        jump = 0
        if key == QtCore.Qt.Key.Key_Left:
            jump = -10 if mods & QtCore.Qt.KeyboardModifier.ShiftModifier else -2
        elif key == QtCore.Qt.Key.Key_Right:
            jump = 10 if mods & QtCore.Qt.KeyboardModifier.ShiftModifier else 2
        elif key == QtCore.Qt.Key.Key_Home:
            self.seek(0.0)
            return
        elif key == QtCore.Qt.Key.Key_End:
            self.seek(self.duration)
            return

        if jump != 0:
            now = self.current_frame / self.sample_rate
            self.seek(now + jump)

    def closeEvent(self, event):
        self.pause()
        event.accept()


def main():
    parser = argparse.ArgumentParser(description="Run the improved Speaker Timeline GUI.")
    parser.add_argument("audio", help="Path to audio file (.wav, .flac, etc.)")
    parser.add_argument("json", help="Path to diarization JSON file")
    args = parser.parse_args()

    pg.setConfigOption("background", "#ffffff")
    pg.setConfigOption("foreground", "#333333")

    app = QtWidgets.QApplication(sys.argv)

    try:
        window = MinimalSpeakerTimeline(audio_path=args.audio, json_path=args.json)
    except Exception as e:
        QtWidgets.QMessageBox.critical(None, "Error", f"Failed to load files:\n{e}")
        sys.exit(1)

    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()