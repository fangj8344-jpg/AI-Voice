from __future__ import annotations

import threading
from pathlib import Path
from typing import TYPE_CHECKING

import customtkinter as ctk
from tkinter import messagebox

if TYPE_CHECKING:
    from app.ui.app import VoiceApp


class SendPage(ctk.CTkFrame):
    def __init__(self, master, app: "VoiceApp") -> None:
        super().__init__(master, fg_color="transparent")
        self.app = app
        self._busy = False
        self._last_output: str | None = None
        self._build()
        self.refresh_models()
        self.refresh_clips()

    def _build(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        ctk.CTkLabel(
            self,
            text="输入文字 → 点发送 → 截取麦克风 → 本地推理",
            font=ctk.CTkFont(size=14),
            anchor="w",
        ).grid(row=0, column=0, sticky="ew", pady=(0, 8))

        form = ctk.CTkFrame(self)
        form.grid(row=1, column=0, sticky="ew")
        form.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(form, text="模型").grid(row=0, column=0, padx=12, pady=8, sticky="w")
        self.model_var = ctk.StringVar(value="")
        self.model_menu = ctk.CTkOptionMenu(form, variable=self.model_var, values=["（请先安装模型）"])
        self.model_menu.grid(row=0, column=1, sticky="ew", padx=12, pady=8)

        ctk.CTkLabel(form, text="关联素材").grid(row=1, column=0, padx=12, pady=8, sticky="w")
        self.clip_var = ctk.StringVar(value="（不使用）")
        self.clip_menu = ctk.CTkOptionMenu(form, variable=self.clip_var, values=["（不使用）"])
        self.clip_menu.grid(row=1, column=1, sticky="ew", padx=12, pady=8)

        ctk.CTkLabel(form, text="录音秒数").grid(row=2, column=0, padx=12, pady=8, sticky="w")
        self.seconds_var = ctk.StringVar(value="3")
        ctk.CTkSegmentedButton(form, values=["2", "3", "5", "8"], variable=self.seconds_var).grid(
            row=2, column=1, sticky="w", padx=12, pady=8
        )

        self.denoise_var = ctk.BooleanVar(value=self.app.app_state.denoise_enabled)
        ctk.CTkSwitch(form, text="发送前降噪", variable=self.denoise_var).grid(
            row=3, column=1, sticky="w", padx=12, pady=4
        )

        ctk.CTkLabel(self, text="文字").grid(row=2, column=0, sticky="w", pady=(10, 4))
        self.text_box = ctk.CTkTextbox(self, height=120)
        self.text_box.grid(row=3, column=0, sticky="nsew")

        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.grid(row=4, column=0, sticky="ew", pady=10)
        self.send_btn = ctk.CTkButton(actions, text="发送（截麦并推理）", height=40, width=180, command=self._send)
        self.send_btn.pack(side="left", padx=(0, 8))
        ctk.CTkButton(actions, text="播放结果", width=100, command=self._play_output).pack(side="left", padx=4)
        ctk.CTkButton(actions, text="打开导出目录", width=120, command=self._open_exports).pack(side="left", padx=4)

        self.result_box = ctk.CTkTextbox(self, height=140)
        self.result_box.grid(row=5, column=0, sticky="ew", pady=(0, 4))
        self.result_box.insert("end", "结果会显示在这里。\n")

    def refresh_models(self) -> None:
        ready = []
        labels = {}
        for m in self.app.catalog.models:
            if self.app.catalog.status_of(m) == "已就绪":
                label = f"{m.name} ({m.id})"
                ready.append(label)
                labels[label] = m.id
        self._model_labels = labels
        if not ready:
            self.model_menu.configure(values=["（请先安装模型）"])
            self.model_var.set("（请先安装模型）")
            return
        self.model_menu.configure(values=ready)
        # restore selection
        selected = self.app.app_state.selected_model_id
        for label, mid in labels.items():
            if mid == selected:
                self.model_var.set(label)
                return
        self.model_var.set(ready[0])
        self.app.app_state.selected_model_id = labels[ready[0]]
        self.app.app_state.save()

    def refresh_clips(self) -> None:
        values = ["（不使用）"]
        mapping = {}
        for c in self.app.library.clips:
            label = f"{c.created_at} | {c.note or c.id}"
            values.append(label)
            mapping[label] = c.id
        self._clip_labels = mapping
        self.clip_menu.configure(values=values)
        if self.clip_var.get() not in values:
            self.clip_var.set("（不使用）")

    def _current_model_id(self) -> str | None:
        label = self.model_var.get()
        return getattr(self, "_model_labels", {}).get(label)

    def _send(self) -> None:
        if self._busy:
            return
        model_id = self._current_model_id()
        if not model_id:
            messagebox.showwarning("提示", "请先在「模型与环境」安装并选择模型")
            return
        text = self.text_box.get("1.0", "end").strip()
        try:
            seconds = float(self.seconds_var.get())
        except ValueError:
            seconds = 3.0

        self._busy = True
        self.send_btn.configure(state="disabled", text="截麦中…")
        self._log(f"开始：模型={model_id}，录制 {seconds}s")

        def worker() -> None:
            try:
                from app.audio_io import record_fixed_seconds

                audio = record_fixed_seconds(seconds, self.app.recorder.sample_rate, self.app.recorder.device)
                self.after(0, lambda: self.send_btn.configure(text="推理中…"))
                result = self.app.inference.run(
                    model_id=model_id,
                    audio=audio,
                    sample_rate=self.app.recorder.sample_rate,
                    text=text,
                    denoise=bool(self.denoise_var.get()),
                    denoise_strength=self.app.app_state.denoise_strength,
                )
                self.after(0, lambda: self._on_result(result))
            except Exception as e:
                self.after(0, lambda: self._on_error(str(e)))

        threading.Thread(target=worker, daemon=True).start()

    def _on_result(self, result) -> None:
        self._busy = False
        self.send_btn.configure(state="normal", text="发送（截麦并推理）")
        self._last_output = result.output_path
        if result.ok:
            self._log(f"[成功] {result.message}\n输出: {result.output_path}\n后端: {result.backend}")
            # persist selected model
            mid = self._current_model_id()
            if mid:
                self.app.app_state.selected_model_id = mid
                self.app.app_state.save()
            messagebox.showinfo("完成", result.message)
        else:
            self._log(f"[失败] {result.message}")
            messagebox.showerror("失败", result.message)

    def _on_error(self, message: str) -> None:
        self._busy = False
        self.send_btn.configure(state="normal", text="发送（截麦并推理）")
        self._log(f"[错误] {message}")
        messagebox.showerror("错误", message)

    def _log(self, text: str) -> None:
        self.result_box.insert("end", text + "\n\n")
        self.result_box.see("end")

    def _play_output(self) -> None:
        if not self._last_output or not Path(self._last_output).exists():
            messagebox.showinfo("提示", "还没有可播放的结果")
            return
        self.app.recorder.play(Path(self._last_output))

    def _open_exports(self) -> None:
        from app.paths import EXPORTS_DIR
        import os

        EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
        os.startfile(str(EXPORTS_DIR))
