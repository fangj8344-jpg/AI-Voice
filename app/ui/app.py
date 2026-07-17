from __future__ import annotations

import customtkinter as ctk

from app.audio_io import Recorder
from app.catalog import Catalog
from app.hardware import detect_hardware
from app.inference import LocalInference
from app.installer import ModelInstaller
from app.library import Library
from app.state import AppState
from app.ui.pages.capture_page import CapturePage
from app.ui.pages.models_page import ModelsPage
from app.ui.pages.send_page import SendPage


class VoiceApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        self.title("声音训练工具")
        self.geometry("1100x720")
        self.minsize(960, 640)

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")

        self.catalog = Catalog()
        self.app_state = AppState.load()
        self.library = Library()
        self.installer = ModelInstaller(self.catalog)
        self.recorder = Recorder()
        self.inference = LocalInference(self.catalog)
        self.hardware = detect_hardware()

        self._build()
        self._apply_topmost(self.app_state.topmost)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        top = ctk.CTkFrame(self, corner_radius=0, fg_color=("gray90", "#1a1d24"))
        top.grid(row=0, column=0, sticky="ew")
        top.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(top, text="声音训练工具", font=ctk.CTkFont(size=18, weight="bold")).grid(
            row=0, column=0, padx=16, pady=12, sticky="w"
        )

        self.topmost_var = ctk.BooleanVar(value=self.app_state.topmost)
        self.topmost_switch = ctk.CTkSwitch(
            top,
            text="窗口置顶",
            variable=self.topmost_var,
            command=self._toggle_topmost,
        )
        self.topmost_switch.grid(row=0, column=2, padx=16, pady=12, sticky="e")

        self.tabview = ctk.CTkTabview(self)
        self.tabview.grid(row=1, column=0, sticky="nsew", padx=12, pady=(8, 4))
        self.tabview.add("模型与环境")
        self.tabview.add("采集与素材库")
        self.tabview.add("发送（本地推理）")

        self.models_page = ModelsPage(
            self.tabview.tab("模型与环境"),
            app=self,
        )
        self.models_page.pack(fill="both", expand=True)

        self.capture_page = CapturePage(
            self.tabview.tab("采集与素材库"),
            app=self,
        )
        self.capture_page.pack(fill="both", expand=True)

        self.send_page = SendPage(
            self.tabview.tab("发送（本地推理）"),
            app=self,
        )
        self.send_page.pack(fill="both", expand=True)

        status = ctk.CTkFrame(self, corner_radius=0, height=36, fg_color=("gray85", "#14171d"))
        status.grid(row=2, column=0, sticky="ew")
        status.grid_columnconfigure(0, weight=1)
        hw = self.hardware
        text = (
            f"CPU: {hw.cpu}  |  GPU: {hw.gpu}  |  后端: {hw.backend}  |  "
            f"磁盘剩余: {hw.disk_free_gb}GB"
        )
        if hw.notes:
            text += f"  |  {hw.notes}"
        self.status_label = ctk.CTkLabel(status, text=text, anchor="w", font=ctk.CTkFont(size=12))
        self.status_label.grid(row=0, column=0, sticky="ew", padx=12, pady=6)

    def _toggle_topmost(self) -> None:
        self._apply_topmost(bool(self.topmost_var.get()))

    def _apply_topmost(self, enabled: bool) -> None:
        self.attributes("-topmost", enabled)
        self.app_state.topmost = enabled
        self.app_state.save()

    def refresh_model_dependent_pages(self) -> None:
        self.send_page.refresh_models()
        self.models_page.refresh()

    def _on_close(self) -> None:
        try:
            if self.recorder.recording:
                self.recorder.stop()
            self.recorder.stop_playback()
        except Exception:
            pass
        self.app_state.save()
        self.destroy()

    def run(self) -> None:
        self.mainloop()
