from __future__ import annotations

import threading
from pathlib import Path
from typing import TYPE_CHECKING

import customtkinter as ctk
from tkinter import filedialog, messagebox

if TYPE_CHECKING:
    from app.ui.app import VoiceApp


class ModelsPage(ctk.CTkFrame):
    def __init__(self, master, app: "VoiceApp") -> None:
        super().__init__(master, fg_color="transparent")
        self.app = app
        self._cards: dict[str, dict] = {}
        self._build()
        self.refresh()

    def _build(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        head.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            head,
            text="选择可跑模型 → 下载并安装环境（AMD 优先 DirectML）",
            font=ctk.CTkFont(size=14),
            anchor="w",
        ).grid(row=0, column=0, sticky="w")
        ctk.CTkButton(head, text="刷新状态", width=100, command=self.refresh).grid(row=0, column=1, padx=6)
        ctk.CTkButton(head, text="取消当前任务", width=120, command=self._cancel).grid(row=0, column=2)

        self.list_frame = ctk.CTkScrollableFrame(self)
        self.list_frame.grid(row=1, column=0, sticky="nsew")
        self.list_frame.grid_columnconfigure(0, weight=1)

        bottom = ctk.CTkFrame(self)
        bottom.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        bottom.grid_columnconfigure(0, weight=1)
        self.progress = ctk.CTkProgressBar(bottom)
        self.progress.grid(row=0, column=0, sticky="ew", padx=8, pady=(8, 4))
        self.progress.set(0)
        self.progress_label = ctk.CTkLabel(bottom, text="空闲", anchor="w")
        self.progress_label.grid(row=1, column=0, sticky="ew", padx=8)
        self.log_box = ctk.CTkTextbox(bottom, height=120)
        self.log_box.grid(row=2, column=0, sticky="ew", padx=8, pady=(4, 8))

    def refresh(self) -> None:
        for child in self.list_frame.winfo_children():
            child.destroy()
        self._cards.clear()
        self.app.catalog.reload()

        for i, model in enumerate(self.app.catalog.models):
            card = ctk.CTkFrame(self.list_frame)
            card.grid(row=i, column=0, sticky="ew", padx=4, pady=6)
            card.grid_columnconfigure(0, weight=1)

            title = f"{model.name}  [{model.recommend}]"
            ctk.CTkLabel(card, text=title, font=ctk.CTkFont(size=15, weight="bold"), anchor="w").grid(
                row=0, column=0, columnspan=3, sticky="ew", padx=12, pady=(10, 2)
            )
            meta = (
                f"类型: {model.type}  |  体积: {model.size_hint}  |  "
                f"资源: {model.vram_hint}  |  后端: {'/'.join(model.backend)}"
            )
            ctk.CTkLabel(card, text=meta, anchor="w", text_color=("#555", "#AAB")).grid(
                row=1, column=0, columnspan=3, sticky="ew", padx=12
            )
            ctk.CTkLabel(card, text=model.description, anchor="w", wraplength=820, justify="left").grid(
                row=2, column=0, columnspan=3, sticky="ew", padx=12, pady=(4, 8)
            )

            status = self.app.catalog.status_of(model)
            status_lbl = ctk.CTkLabel(card, text=f"状态：{status}", width=120, anchor="w")
            status_lbl.grid(row=3, column=0, sticky="w", padx=12, pady=(0, 10))

            btn_frame = ctk.CTkFrame(card, fg_color="transparent")
            btn_frame.grid(row=3, column=1, columnspan=2, sticky="e", padx=8, pady=(0, 10))

            install_btn = ctk.CTkButton(
                btn_frame,
                text="下载/安装" if status != "已就绪" else "重新安装",
                width=110,
                state="normal" if model.enabled else "disabled",
                command=lambda m=model.id: self._start_install(m),
            )
            install_btn.pack(side="left", padx=4)

            repair_btn = ctk.CTkButton(
                btn_frame,
                text="修复",
                width=70,
                state="normal" if model.enabled else "disabled",
                command=lambda m=model.id: self._start_repair(m),
            )
            repair_btn.pack(side="left", padx=4)

            if model.supports_local_import and model.enabled:
                import_btn = ctk.CTkButton(
                    btn_frame,
                    text="本地导入 ONNX",
                    width=120,
                    command=lambda m=model.id: self._import_local(m),
                )
                import_btn.pack(side="left", padx=4)

            select_btn = ctk.CTkButton(
                btn_frame,
                text="设为当前",
                width=90,
                state="normal" if status == "已就绪" else "disabled",
                command=lambda m=model.id: self._select_model(m),
            )
            select_btn.pack(side="left", padx=4)

            if not model.enabled:
                ctk.CTkLabel(
                    card,
                    text=model.disabled_reason or "不可用",
                    text_color="#E07A5F",
                    anchor="w",
                ).grid(row=4, column=0, columnspan=3, sticky="ew", padx=12, pady=(0, 8))

            self._cards[model.id] = {
                "status": status_lbl,
                "select": select_btn,
                "install": install_btn,
            }

    def _append_log(self, line: str) -> None:
        self.log_box.insert("end", line + "\n")
        self.log_box.see("end")

    def _set_progress(self, message: str, value: float) -> None:
        self.progress_label.configure(text=message)
        self.progress.set(max(0.0, min(1.0, value)))

    def _ui(self, fn) -> None:
        self.after(0, fn)

    def _start_install(self, model_id: str) -> None:
        if self.app.installer.busy:
            messagebox.showinfo("提示", "已有安装任务进行中")
            return
        self._append_log(f"—— 开始安装 {model_id} ——")

        def worker() -> None:
            result = self.app.installer.install(
                model_id,
                on_progress=lambda m, p: self._ui(lambda: self._set_progress(m, p)),
                on_log=lambda m: self._ui(lambda msg=m: self._append_log(msg)),
            )
            self._ui(lambda: self._on_done(result.ok, result.message))

        threading.Thread(target=worker, daemon=True).start()

    def _start_repair(self, model_id: str) -> None:
        if self.app.installer.busy:
            messagebox.showinfo("提示", "已有安装任务进行中")
            return
        if not messagebox.askyesno("确认", "修复将清除该模型目录并重新安装，继续？"):
            return

        def worker() -> None:
            result = self.app.installer.repair(
                model_id,
                on_progress=lambda m, p: self._ui(lambda: self._set_progress(m, p)),
                on_log=lambda m: self._ui(lambda msg=m: self._append_log(msg)),
            )
            self._ui(lambda: self._on_done(result.ok, result.message))

        threading.Thread(target=worker, daemon=True).start()

    def _on_done(self, ok: bool, message: str) -> None:
        self._append_log(message)
        self.refresh()
        self.app.refresh_model_dependent_pages()
        if ok:
            messagebox.showinfo("完成", message)
        else:
            messagebox.showerror("失败", message)

    def _cancel(self) -> None:
        self.app.installer.cancel()
        self._append_log("已请求取消…")

    def _import_local(self, model_id: str) -> None:
        path = filedialog.askopenfilename(
            title="选择 ONNX 模型",
            filetypes=[("ONNX", "*.onnx"), ("All", "*.*")],
        )
        if not path:
            return
        result = self.app.installer.import_local_onnx(model_id, Path(path))
        self._append_log(result.message)
        self.refresh()
        self.app.refresh_model_dependent_pages()
        if result.ok:
            messagebox.showinfo("完成", result.message)
        else:
            messagebox.showerror("失败", result.message)

    def _select_model(self, model_id: str) -> None:
        self.app.app_state.selected_model_id = model_id
        self.app.app_state.save()
        self.app.send_page.refresh_models()
        messagebox.showinfo("已选择", f"当前模型：{model_id}")
