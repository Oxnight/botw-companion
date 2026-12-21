"""The first-launch window of the Linux AppImage, in the style of the Windows wizard.

Everything is drawn on one canvas: Tk widgets cannot be transparent over the
background artwork, and their own look differs from one desktop to another.
"""

from __future__ import annotations

from pathlib import Path
import threading
import tkinter
from tkinter import font as tkfont

from .i18n import message
from .linux_desktop import APPLICATION_ID
from .linux_installer import LANGUAGE_PROMPT, Answer, languages


# The same artwork and licence as the Windows installer, shipped in the package.
PACKAGE_ROOT = Path(__file__).resolve().parents[1]
ARTWORK_ROOT = PACKAGE_ROOT / "windows" / "installer"
LICENSE_PATH = PACKAGE_ROOT / "LICENSE"
# Canvas size of the committed artwork at 100 % and 200 %.
ARTWORK = {
    1: ("wizard-back-596x432.png", "wizard-side-202x386.png", "wizard-small-58.png"),
    2: ("wizard-back-1192x864.png", "wizard-side-403x772.png", "wizard-small-116.png"),
}
SIZE = (596, 432)
# Colours of botw_companion/web/style.css and of the Windows dark style.
BACKGROUND = "#0b1115"
TEXT = "#f2f4eb"
MUTED = "#91a29e"
GOLD = "#d5b765"
FIELD = "#1b1b1b"
BORDER = "#555555"
BUTTON = "#333333"
ACCENT = "#4cc2ff"
# Georgia is rarely installed on Linux; these have the same role.
SERIF_FAMILIES = ("Georgia", "Liberation Serif", "DejaVu Serif", "Noto Serif")


class SetupWindow:
    def __init__(self, icon: Path, logger) -> None:
        self.logger = logger
        self.root = tkinter.Tk(className=APPLICATION_ID)
        self.root.withdraw()
        self.root.resizable(False, False)
        self.scale = 2 if self.root.winfo_fpixels("1i") >= 168 else 1
        back, side, small = ARTWORK[self.scale]
        self.back = tkinter.PhotoImage(file=ARTWORK_ROOT / back)
        self.side = tkinter.PhotoImage(file=ARTWORK_ROOT / side)
        self.small = tkinter.PhotoImage(file=ARTWORK_ROOT / small)
        if icon.is_file():
            self.icon = tkinter.PhotoImage(file=icon)
            self.root.iconphoto(True, self.icon)
        families = set(tkfont.families(self.root))
        self.serif = next((name for name in SERIF_FAMILIES if name in families), "serif")
        self.sans = tkfont.nametofont("TkDefaultFont").actual("family")
        self.canvas = tkinter.Canvas(self.root, highlightthickness=0, background=BACKGROUND)
        self.canvas.pack()
        self.result = tkinter.StringVar(self.root)
        self.language = None
        self.focusable: list[tuple[str, object]] = []
        self.focus = 0
        self.primary = None
        self.keyboard = False
        self.root.protocol("WM_DELETE_WINDOW", lambda: self.result.set("cancel"))
        self.root.bind("<Escape>", lambda _event: self.result.set("cancel"))
        self.root.bind("<Tab>", lambda _event: self._move_focus(1))
        self.root.bind("<Shift-Tab>", lambda _event: self._move_focus(-1))
        self.root.bind("<ISO_Left_Tab>", lambda _event: self._move_focus(-1))
        self.root.bind("<space>", lambda _event: self._activate(primary=False))
        self.root.bind("<Return>", lambda _event: self._activate(primary=True))

    def close(self) -> None:
        self.root.destroy()

    # Drawing, in the coordinates of the 100 % artwork.

    def _px(self, value: int) -> int:
        return value * self.scale

    def _font(self, size: int, *, serif: bool = False, bold: bool = False) -> tuple:
        # A negative size is in pixels, so that text follows the artwork.
        return (self.serif if serif else self.sans, -self._px(size), "bold" if bold else "normal")

    def _page(self, name: str, title: str, size: tuple[int, int] = SIZE) -> None:
        self.logger.info("Assistant : page %s", name)
        self.canvas.delete("all")
        for child in self.canvas.winfo_children():
            child.destroy()
        width, height = self._px(size[0]), self._px(size[1])
        self.canvas.configure(width=width, height=height)
        self.canvas.create_image(0, 0, image=self.back, anchor="nw")
        self.root.title(title)
        self.focusable, self.focus, self.primary = [], 0, None
        for key in ("<Up>", "<Down>", "<Prior>", "<Next>"):
            self.root.unbind(key)

    def _show(self) -> str:
        """Display the page and wait for the button that leaves it."""
        # Return presses the main button, which is "No" for a question.
        if self.focusable and self.focusable[0][0].startswith("button-"):
            self.focus = next((index for index, (_tag, press) in enumerate(self.focusable)
                               if press is self.primary), 0)
        self._draw_focus()
        self.result.set("")
        self.root.deiconify()
        self.root.focus_force()
        self.root.wait_variable(self.result)
        return self.result.get()

    def _text(self, x: int, y: int, text: str, width: int, *, size: int = 13, color: str = TEXT,
              serif: bool = False, bold: bool = False) -> int:
        item = self.canvas.create_text(
            self._px(x), self._px(y), text=text, width=self._px(width), anchor="nw", fill=color,
            font=self._font(size, serif=serif, bold=bold))
        return self.canvas.bbox(item)[3] // self.scale

    def _heading(self, heading: str, description: str) -> None:
        self.canvas.create_image(self._px(582), self._px(6), image=self.small, anchor="ne")
        bottom = self._text(24, 12, heading, 480, size=15, color=GOLD, serif=True, bold=True)
        self._text(36, bottom + 2, description, 470, size=12)

    def _button(self, right: int, bottom: int, label: str, value: str, *, primary: bool = False,
                enabled: bool = True) -> int:
        """Draw one button from the right edge and return the next right edge."""
        tag = f"button-{value}"
        font = self._font(12)
        width = max(80, tkfont.Font(root=self.root, font=font).measure(label) // self.scale + 24)
        box = [self._px(v) for v in (right - width, bottom - 26, right, bottom)]
        fill = ACCENT if primary and enabled else BUTTON
        color = "#000000" if primary and enabled else TEXT if enabled else MUTED
        self.canvas.delete(tag)
        self.canvas.create_rectangle(*box, fill=fill, outline=ACCENT if fill == ACCENT else BORDER, tags=tag)
        self.canvas.create_text((box[0] + box[2]) // 2, (box[1] + box[3]) // 2, text=label,
                                fill=color, font=font, tags=tag)
        if enabled:
            press = lambda: self.result.set(value)
            self.canvas.tag_bind(tag, "<Button-1>", lambda _event: press())
            self.focusable.append((tag, press))
            if primary:
                self.primary = press
        else:
            self.canvas.tag_unbind(tag, "<Button-1>")
        return right - width - 8

    def _footer(self, language: str, *, primary: str, value: str, back: bool = True,
                enabled: bool = True) -> None:
        right = self._button(582, 420, message("linux-setup-cancel", language), "cancel")
        right = self._button(right, 420, message(primary, language), value, primary=True, enabled=enabled)
        if back:
            self._button(right, 420, message("linux-setup-back", language), "back")

    def _choice(self, x: int, y: int, label: str, tag: str, *, checked: bool, radio: bool, press) -> None:
        self.canvas.delete(tag)
        box = [self._px(v) for v in (x, y + 2, x + 13, y + 15)]
        shape = self.canvas.create_oval if radio else self.canvas.create_rectangle
        shape(*box, fill=ACCENT if checked else FIELD, outline=ACCENT if checked else BORDER, tags=tag)
        if checked and radio:
            inner = [self._px(v) for v in (x + 4, y + 6, x + 9, y + 11)]
            shape(*inner, fill="#000000", outline="", tags=tag)
        elif checked:
            tick = [self._px(v) for v in (x + 3, y + 8, x + 5, y + 11, x + 10, y + 5)]
            self.canvas.create_line(*tick, fill="#000000", width=self._px(2), tags=tag)
        self.canvas.create_text(self._px(x + 22), self._px(y), text=label, anchor="nw", fill=TEXT,
                                font=self._font(13), tags=tag)
        self.canvas.tag_bind(tag, "<Button-1>", lambda _event: press())
        entry = (tag, press)
        for index, (existing, _press) in enumerate(self.focusable):
            if existing == tag:
                self.focusable[index] = entry
                return
        self.focusable.append(entry)

    # Keyboard: Tab moves, Space presses, Return presses the main button.

    def _draw_focus(self) -> None:
        self.canvas.delete("focus")
        if self.keyboard and self.focusable:
            box = self.canvas.bbox(self.focusable[self.focus % len(self.focusable)][0])
            if box:
                self.canvas.create_rectangle(box[0] - 3, box[1] - 3, box[2] + 3, box[3] + 3,
                                             outline=GOLD, dash=(2, 2), tags="focus")

    def _move_focus(self, step: int) -> str:
        self.keyboard = True
        if self.focusable:
            self.focus = (self.focus + step) % len(self.focusable)
            self._draw_focus()
        return "break"

    def _activate(self, *, primary: bool) -> str:
        if self.focusable:
            tag, press = self.focusable[self.focus % len(self.focusable)]
            if primary and not tag.startswith("button-") and self.primary:
                press = self.primary
            press()
        return "break"

    # Pages.

    def _language_page(self) -> str | None:
        options = languages()
        chosen = [options[0][0]]
        self._page("langue", LANGUAGE_PROMPT, (340, 190))
        self._text(20, 16, LANGUAGE_PROMPT, 300, size=15, color=GOLD, serif=True, bold=True)

        def select(identity: str) -> None:
            chosen[0] = identity
            for index, (key, name) in enumerate(options):
                self._choice(24, 50 + index * 26, name, f"language-{key}", checked=key == identity,
                             radio=True, press=lambda key=key: select(key))
            self._draw_focus()

        select(chosen[0])
        self._button(328, 180, "OK", "next", primary=True)
        return chosen[0] if self._show() == "next" else None

    def setup(self, *, language: str | None, destination: Path, offers_desktop: bool,
              remember, install) -> Answer | None:
        if language is None:
            language = self._language_page()
            if language is None:
                return None
            remember(language)
        title = message("linux-setup-title", language)
        accepted, shortcut, portable = False, offers_desktop, False
        page = 0
        while page < 5:
            name = ("bienvenue", "licence", "dossier", "options", "pret")[page]
            self._page(name, title)
            if name == "bienvenue":
                self.canvas.create_image(0, 0, image=self.side, anchor="nw")
                bottom = self._text(224, 20, message("linux-setup-welcome-heading", language), 350,
                                    size=22, color=GOLD, serif=True)
                self._text(224, bottom + 24, message("linux-setup-welcome-text", language), 350)
                self._footer(language, primary="linux-setup-next", value="next", back=False)
            elif name == "licence":
                self._heading(message("linux-setup-license-heading", language),
                              message("linux-setup-license-text", language))
                self._license()

                def answer(value: bool) -> None:
                    nonlocal accepted
                    accepted = value
                    for index, (choice, key) in enumerate(((True, "accept"), (False, "decline"))):
                        self._choice(44, 326 + index * 24, message(f"linux-setup-license-{key}", language),
                                     f"license-{key}", checked=accepted == choice, radio=True,
                                     press=lambda choice=choice: answer(choice))
                    self.focusable = [entry for entry in self.focusable if not entry[0].startswith("button-")]
                    self.primary = None
                    self._footer(language, primary="linux-setup-next", value="next", enabled=accepted)
                    self._draw_focus()

                answer(accepted)
            elif name == "dossier":
                self._heading(message("linux-setup-folder-heading", language),
                              message("linux-setup-folder-text", language))
                self.canvas.create_rectangle(self._px(44), self._px(150), self._px(552), self._px(180),
                                             fill=FIELD, outline=BORDER)
                self._text(52, 157, str(destination), 492, size=12)
                self._footer(language, primary="linux-setup-next", value="next")
            elif name == "options":
                self._heading(message("linux-setup-options-heading", language),
                              message("linux-setup-options-text", language))

                def toggle(key: str | None = None) -> None:
                    nonlocal shortcut, portable
                    if key == "desktop":
                        shortcut, portable = not shortcut, False
                    elif key == "portable":
                        portable = not portable
                        shortcut = shortcut and not portable
                    if offers_desktop:
                        self._choice(44, 110, message("linux-setup-option-desktop", language),
                                     "option-desktop", checked=shortcut, radio=False,
                                     press=lambda: toggle("desktop"))
                    self._choice(44, 140, message("linux-setup-option-portable", language),
                                 "option-portable", checked=portable, radio=False,
                                 press=lambda: toggle("portable"))
                    self._draw_focus()

                toggle()
                self._footer(language, primary="linux-setup-next", value="next")
            else:
                self._heading(message("linux-setup-ready-heading", language),
                              message("linux-setup-ready-text", language))
                bottom = self._text(44, 100, str(destination), 508, size=12)
                if shortcut:
                    self._text(44, bottom + 16, message("linux-setup-ready-shortcut", language), 508)
                self._footer(language, primary="linux-setup-install", value="next")
            pressed = self._show()
            if pressed == "cancel":
                return None
            if name == "options" and pressed == "next" and portable:
                return Answer("portable")
            page += 1 if pressed == "next" else -1
        mode = "desktop" if shortcut else "menu"
        self.copy(language, lambda progress: install(mode, progress))
        return Answer(mode, launch=self._finished(language, title))

    def _license(self) -> None:
        text = tkinter.Text(self.canvas, wrap="word", font=self._font(11), background=FIELD,
                            foreground=TEXT, relief="flat", highlightthickness=1,
                            highlightbackground=BORDER, padx=self._px(8), pady=self._px(6), takefocus=False)
        text.insert("1.0", LICENSE_PATH.read_text(encoding="utf-8"))
        text.configure(state="disabled")
        scrollbar = tkinter.Scrollbar(self.canvas, command=text.yview, width=self._px(12), background=BUTTON,
                                      activebackground=BORDER, troughcolor=FIELD, borderwidth=0,
                                      highlightthickness=0, takefocus=False)
        text.configure(yscrollcommand=scrollbar.set)
        self.canvas.create_window(self._px(44), self._px(76), window=text, anchor="nw",
                                  width=self._px(496), height=self._px(238))
        self.canvas.create_window(self._px(540), self._px(76), window=scrollbar, anchor="nw",
                                  width=self._px(12), height=self._px(238))
        for key, amount, unit in (("<Up>", -1, "units"), ("<Down>", 1, "units"),
                                  ("<Prior>", -1, "pages"), ("<Next>", 1, "pages")):
            self.root.bind(key, lambda _event, amount=amount, unit=unit: text.yview_scroll(amount, unit))

    def copy(self, language: str, work) -> None:
        """Run a copy behind the progress page; work receives the progress call."""
        self._page("installation", message("linux-setup-title", language))
        self._heading(message("linux-setup-installing-heading", language),
                      message("linux-setup-installing-text", language))
        self.canvas.create_rectangle(self._px(44), self._px(120), self._px(552), self._px(134),
                                     fill=FIELD, outline=BORDER)
        bar = self.canvas.create_rectangle(self._px(44), self._px(120), self._px(44), self._px(134),
                                           fill=ACCENT, outline="")
        done, failure = [0.0], []

        def run() -> None:
            try:
                work(lambda fraction: done.__setitem__(0, fraction))
            except OSError as exc:
                failure.append(exc)

        # The copy runs aside so that the window keeps answering.
        worker = threading.Thread(target=run, daemon=True)

        def watch() -> None:
            self.canvas.coords(bar, self._px(44), self._px(120),
                               self._px(44) + int(self._px(508) * min(done[0], 1.0)), self._px(134))
            if worker.is_alive():
                self.root.after(100, watch)
            else:
                self.result.set("done")

        self.result.set("")
        self.root.protocol("WM_DELETE_WINDOW", lambda: None)
        worker.start()
        self.root.after(100, watch)
        self.root.deiconify()
        while self.result.get() != "done":
            self.root.wait_variable(self.result)
        self.root.protocol("WM_DELETE_WINDOW", lambda: self.result.set("cancel"))
        if failure:
            self.inform("linux-setup-failed", language)
            raise failure[0]

    def _finished(self, language: str, title: str) -> bool:
        launch = True
        self._page("fin", title)
        self.canvas.create_image(0, 0, image=self.side, anchor="nw")
        bottom = self._text(224, 20, message("linux-setup-done-heading", language), 350,
                            size=22, color=GOLD, serif=True)
        bottom = self._text(224, bottom + 24, message("linux-setup-done-text", language), 350)

        def toggle(value: bool) -> None:
            nonlocal launch
            launch = value
            self._choice(224, bottom + 24, message("linux-setup-launch", language), "option-launch",
                         checked=launch, radio=False, press=lambda: toggle(not launch))
            self._draw_focus()

        toggle(launch)
        self._button(582, 420, message("linux-setup-finish", language), "next", primary=True)
        # Closing the last page keeps the installation and the choice shown.
        self._show()
        return launch

    # The other questions of the installer, in the same style.

    def confirm(self, identity: str, language: str) -> bool:
        self._page("question", "BOTW Companion", (460, 180))
        self._text(24, 28, message(identity, language), 412, size=14)
        right = self._button(446, 166, message("linux-setup-no", language), "cancel", primary=True)
        self._button(right, 166, message("linux-setup-yes", language), "next")
        return self._show() == "next"

    def inform(self, identity: str, language: str) -> None:
        self._page("information", "BOTW Companion", (460, 180))
        self._text(24, 28, message(identity, language), 412, size=14)
        self._button(446, 166, "OK", "next", primary=True)
        self._show()
