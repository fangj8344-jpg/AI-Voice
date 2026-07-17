from __future__ import annotations

import threading
from pathlib import Path
from typing import TYPE_CHECKING

import customtkinter as ctk
from tkinter import messagebox, simpledialog

from app.denoise import denoise_audio
from app.library import Library

if TYPE_CHECKING:
    from app.ui.app import VoiceApp


class CapturePage(ctk.CTkFrame):
    def __init__(self, master, app: "VoiceApp") -> None:
        super().__init__(master, fg_color="transparent")
        self.app = app
        self._selected_ids: set[str] = set()
        self._build()
        self._load_devices()
        self.refresh_library()

    def _build(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        left = ctk.CTkFrame(self)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        left.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(left, text="声音截取", font=ctk.CTkFont(size=16, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=12, pady=(12, 8)
        )

        self.device_var = ctk.StringVar(value="默认麦克风")
        self.device_menu = ctk.CTkOptionMenu(left, variable=self.device_var, values=["默认麦克风"], command=self._on_device)
        self.device_menu.grid(row=1, column=0, sticky="ew", padx=12, pady=4)

        self.denoise_var = ctk.BooleanVar(value=self.app.app_state.denoise_enabled)
        ctk.CTkSwitch(left, text="启用降噪", variable=self.denoise_var, command=self._save_denoise).grid(
            row=2, column=0, sticky="w", padx=12, pady=6
        )

        self.strength_var = ctk.StringVar(value=self.app.app_state.denoise_strength)
        ctk.CTkLabel(left, text="降噪强度").grid(row=3, column=0, sticky="w", padx=12)
        ctk.CTkSegmentedButton(
            left,
            values=["低", "中", "高"],
            variable=self.strength_var,
            command=lambda _v: self._save_denoise(),
        ).grid(row=4, column=0, sticky="ew", padx=12, pady=4)

        self.note_entry = ctk.CTkEntry(left, placeholder_text="备注（保存时写入）")
        self.note_entry.grid(row=5, column=0, sticky="ew", padx=12, pady=8)

        self.rec_btn = ctk.CTkButton(left, text="截取声音（开始）", height=40, command=self._toggle_record)
        self.rec_btn.grid(row=6, column=0, sticky="ew", padx=12, pady=8)

        self.level = ctk.CTkProgressBar(left)
        self.level.grid(row=7, column=0, sticky="ew", padx=12, pady=4)
        self.level.set(0)

        self.status = ctk.CTkLabel(left, text="待命", anchor="w")
        self.status.grid(row=8, column=0, sticky="ew", padx=12, pady=(4, 12))

        right = ctk.CTkFrame(self)
        right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(2, weight=1)

        ctk.CTkLabel(right, text="素材库", font=ctk.CTkFont(size=16, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=12, pady=(12, 8)
        )

        search_row = ctk.CTkFrame(right, fg_color="transparent")
        search_row.grid(row=1, column=0, sticky="ew", padx=12)
        search_row.grid_columnconfigure(0, weight=1)
        self.search_var = ctk.StringVar()
        ctk.CTkEntry(search_row, textvariable=self.search_var, placeholder_text="搜索备注…").grid(
            row=0, column=0, sticky="ew", padx=(0, 6)
        )
        ctk.CTkButton(search_row, text="搜索", width=70, command=self.refresh_library).grid(row=0, column=1)

        self.listbox = ctk.CTkScrollableFrame(right)
        self.listbox.grid(row=2, column=0, sticky="nsew", padx=8, pady=8)

        actions = ctk.CTkFrame(right, fg_color="transparent")
        actions.grid(row=3, column=0, sticky="ew", padx=12, pady=(0, 12))
        ctk.CTkButton(actions, text="播放", width=80, command=self._play_selected).pack(side="left", padx=4)
        ctk.CTkButton(actions, text="改备注", width=80, command=self._rename_selected).pack(side="left", padx=4)
        ctk.CTkButton(actions, text="删除", width=80, command=self._delete_selected).pack(side="left", padx=4)
        ctk.CTkButton(actions, text="刷新", width=80, command=self.refresh_library).pack(side="left", padx=4)

        self._tick_level()

    def _save_denoise(self) -> None:
        self.app.app_state.denoise_enabled = bool(self.denoise_var.get())
        self.app.app_state.denoise_strength = self.strength_var.get()
        self.app.app_state.save()

    def _load_devices(self) -> None:
        devices = self.app.recorder.list_input_devices()
        values = ["默认麦克风"] + [f"[{d.index}] {d.name}" for d in devices]
        self._device_map = {f"[{d.index}] {d.name}": d.index for d in devices}
        self.device_menu.configure(values=values)
        if self.app.app_state.last_input_device and self.app.app_state.last_input_device in values:
            self.device_var.set(self.app.app_state.last_input_device)
            self._on_device(self.app.app_state.last_input_device)

    def _on_device(self, value: str) -> None:
        if value == "默认麦克风":
            self.app.recorder.set_device(None, "默认麦克风")
        else:
            idx = self._device_map.get(value)
            self.app.recorder.set_device(idx, value)
        self.app.app_state.last_input_device = value
        self.app.app_state.save()

    def _toggle_record(self) -> None:
        if not self.app.recorder.recording:
            try:
                self.app.recorder.start()
            except Exception as e:
                messagebox.showerror("录音失败", str(e))
                return
            self.rec_btn.configure(text="截取声音（停止并保存）", fg_color="#B85C38")
            self.status.configure(text="录音中…")
        else:
            audio, duration = self.app.recorder.stop()
            self.rec_btn.configure(text="截取声音（开始）", fg_color=("#3a7ebf", "#1f538d"))
            if duration < 0.2:
                self.status.configure(text="录音太短，已丢弃")
                return
            note = self.note_entry.get().strip()
            if not note:
                note = simpledialog.askstring("备注", "给这段声音写个备注：", parent=self) or ""
            denoised = bool(self.denoise_var.get())
            strength = self.strength_var.get()

            def worker() -> None:
                processed = audio
                if denoised:
                    processed = denoise_audio(audio, self.app.recorder.sample_rate, strength)
                path = Library.new_recording_path()
                self.app.recorder.save_wav(processed, path)
                clip = self.app.library.add(
                    path,
                    duration,
                    note,
                    denoised=denoised,
                    device_name=self.app.recorder.device_name,
                )
                self.after(0, lambda: self._after_save(clip.id, duration))

            self.status.configure(text="保存中（含降噪）…" if denoised else "保存中…")
            threading.Thread(target=worker, daemon=True).start()

    def _after_save(self, clip_id: str, duration: float) -> None:
        self.status.configure(text=f"已保存 {duration:.1f}s（{clip_id}）")
        self.note_entry.delete(0, "end")
        self.refresh_library()
        self.app.send_page.refresh_clips()

    def _tick_level(self) -> None:
        if self.app.recorder.recording:
            # map RMS roughly into 0..1
            lv = min(1.0, self.app.recorder.level * 8)
            self.level.set(lv)
        else:
            self.level.set(0)
        self.after(80, self._tick_level)

    def refresh_library(self) -> None:
        for child in self.listbox.winfo_children():
            child.destroy()
        clips = self.app.library.search(self.search_var.get())
        self._row_vars: dict[str, ctk.BooleanVar] = {}
        for i, clip in enumerate(clips):
            row = ctk.CTkFrame(self.listbox)
            row.grid(row=i, column=0, sticky="ew", padx=4, pady=4)
            row.grid_columnconfigure(1, weight=1)
            var = ctk.BooleanVar(value=clip.id in self._selected_ids)
            self._row_vars[clip.id] = var

            def toggle(cid=clip.id, v=var) -> None:
                if v.get():
                    self._selected_ids.add(cid)
                else:
                    self._selected_ids.discard(cid)

            ctk.CTkCheckBox(row, text="", variable=var, width=24, command=toggle).grid(row=0, column=0, padx=4)
            dn = "降噪" if clip.denoised else "原声"
            text = f"{clip.created_at}  |  {clip.duration_sec:.1f}s  |  {dn}\n备注：{clip.note or '（无）'}"
            ctk.CTkLabel(row, text=text, anchor="w", justify="left").grid(row=0, column=1, sticky="ew", padx=4, pady=6)

    def _selected_clip_ids(self) -> list[str]:
        return [cid for cid, var in getattr(self, "_row_vars", {}).items() if var.get()]

    def _play_selected(self) -> None:
        ids = self._selected_clip_ids()
        if not ids:
            messagebox.showinfo("提示", "请先勾选一条素材")
            return
        clip = self.app.library.get(ids[0])
        if not clip or not Path(clip.path).exists():
            messagebox.showerror("错误", "文件不存在")
            return
        self.app.recorder.play(Path(clip.path))

    def _rename_selected(self) -> None:
        ids = self._selected_clip_ids()
        if not ids:
            messagebox.showinfo("提示", "请先勾选一条素材")
            return
        clip = self.app.library.get(ids[0])
        if not clip:
            return
        note = simpledialog.askstring("改备注", "新的备注：", initialvalue=clip.note, parent=self)
        if note is None:
            return
        self.app.library.update_note(clip.id, note)
        self.refresh_library()

    def _delete_selected(self) -> None:
        ids = self._selected_clip_ids()
        if not ids:
            messagebox.showinfo("提示", "请先勾选素材")
            return
        if not messagebox.askyesno("确认", f"删除选中的 {len(ids)} 条素材？"):
            return
        for cid in ids:
            self.app.library.delete(cid)
            self._selected_ids.discard(cid)
        self.refresh_library()
        self.app.send_page.refresh_clips()
