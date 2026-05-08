import pdfplumber
import json
import re
import os
import glob
from collections import defaultdict
import tkinter as tk
from tkinter import filedialog, scrolledtext, messagebox, ttk
import threading
import sys
from pathlib import Path
import argparse


# ==========================================
# SHARED: Print Redirector
# ==========================================
class PrintRedirector:
    def __init__(self, text_widget):
        self.text_widget = text_widget

    def write(self, text):
        self.text_widget.config(state=tk.NORMAL)
        self.text_widget.insert(tk.END, text)
        self.text_widget.see(tk.END)
        self.text_widget.config(state=tk.DISABLED)

    def flush(self):
        pass


# ==========================================
# MODULE 1: SCHEDULE EXTRACTOR
# ==========================================
def parse_cell(cell_text, day, room):
    if not cell_text or not cell_text.strip() or "SUN" in day.upper():
        return []

    time_heal_pattern = re.compile(
        r'(\d{1,2}:\d{2})\s*\n?\s*([ap]m)\s*\n?\s*to\s*\n?\s*(\d{1,2}:\d{2})\s*\n?\s*([ap]m)',
        re.IGNORECASE
    )
    cell_text = time_heal_pattern.sub(r'\1 \2 to \3 \4', cell_text)

    lines = [line.strip() for line in cell_text.split('\n') if line.strip()]
    if len(lines) < 4:
        return []

    instructor = lines[-1]
    time_pattern = re.compile(r'\d{1,2}:\d{2}\s*[ap]m\s*to\s*\d{1,2}:\d{2}\s*[ap]m', re.IGNORECASE)
    time_indices = [idx for idx, line in enumerate(lines) if time_pattern.search(line)]

    if not time_indices:
        return []

    schedules = []
    for i, t_idx in enumerate(time_indices):
        time_str = lines[t_idx]
        section = lines[t_idx + 1] if t_idx + 1 < len(lines) else "Unknown Section"

        if i + 1 < len(time_indices):
            end_idx = time_indices[i + 1]
        else:
            end_idx = len(lines) - 1

        subject_lines = lines[t_idx + 2: end_idx]
        subject = " ".join(subject_lines)

        schedules.append({
            "room": room,
            "day": day.upper(),
            "time": time_str,
            "section": section,
            "subject": subject,
            "instructor": instructor
        })
    return schedules


def extract_pdf_schedule(pdf_path, master_data_dict):
    try:
        with pdfplumber.open(pdf_path) as pdf:
            page = pdf.pages[0]
            filename_fallback = os.path.splitext(os.path.basename(pdf_path))[0].upper()
            room_number = filename_fallback

            try:
                page_text = page.extract_text()
                if page_text:
                    room_match = re.search(r'Room\s*#\s*:\s*([a-zA-Z0-9_-]+)', page_text, re.IGNORECASE)
                    if room_match:
                        room_number = room_match.group(1).upper()
            except Exception:
                print(f"  -> Warning: Header text unreadable in {os.path.basename(pdf_path)}. Using filename as Room #.")

            table = page.extract_table()

            if table:
                headers = []
                start_row = 0
                for row_idx, row in enumerate(table):
                    row_text = [str(cell).upper().strip() for cell in row if cell]
                    if any("MONDAY" in text for text in row_text) or any("TUESDAY" in text for text in row_text):
                        headers = [str(h).replace('\n', '').strip().upper() for h in row]
                        start_row = row_idx + 1
                        break

                if not headers:
                    print(f"  -> Skipping {os.path.basename(pdf_path)}: No schedule headers found.")
                    return

                for row in table[start_row:]:
                    for col_index, cell in enumerate(row):
                        if col_index < len(headers):
                            day = headers[col_index]
                            if not day or day == "NONE":
                                continue
                            parsed_blocks = parse_cell(cell, day, room_number)
                            for block in parsed_blocks:
                                r = block.pop("room")
                                d = block.pop("day")
                                master_data_dict[r][d].append(block)

                print(f"  -> Success: {os.path.basename(pdf_path)} extracted as Room {room_number}")
            else:
                print(f"  -> Skipping {os.path.basename(pdf_path)}: No tables detected.")
    except Exception as e:
        print(f"  -> ERROR processing {os.path.basename(pdf_path)}: {e}")


def process_schedule_pdfs(input_folder, output_folder):
    print(f"Scanning folder: '{input_folder}' for PDFs...")
    master_data = defaultdict(lambda: defaultdict(list))
    pdf_files = glob.glob(os.path.join(input_folder, '*.pdf'))

    if not pdf_files:
        print(f"No PDF files found in '{input_folder}'. Please check the folder.")
        return

    print(f"Found {len(pdf_files)} PDF files. Starting extraction...\n")

    for pdf_file in pdf_files:
        extract_pdf_schedule(pdf_file, master_data)

    print(f"\nExtraction complete. Saving to '{output_folder}' folder...")
    os.makedirs(output_folder, exist_ok=True)

    for room_number, room_schedule in master_data.items():
        room_json_data = {room_number: room_schedule}
        output_file_path = os.path.join(output_folder, f"{room_number}.json")
        with open(output_file_path, 'w', encoding='utf-8') as f:
            json.dump(room_json_data, f, indent=4, ensure_ascii=False)
        print(f"  -> Saved {output_file_path}")

    print(f"\nDone! {len(master_data)} room(s) extracted successfully.")


# ==========================================
# MODULE 2: EQUIPMENT EXTRACTOR
# ==========================================
def clean_spaces(text: str) -> str:
    text = re.sub(r"[\n\r]+", " ", text)
    return re.sub(r" {2,}", " ", text).strip()


def normalize_pdf_text(text: str) -> str:
    fixes = [
        (r'\bS WITCH\b', 'SWITCH'),
        (r'\bS oftware\b', 'Software'),
        (r'\bI NTERACTIVEBOARD\b', 'INTERACTIVEBOARD'),
        (r'\bP RINTER\b', 'PRINTER'),
        (r'\bA RDUINO\b', 'ARDUINO'),
    ]
    for pattern, replacement in fixes:
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
    return text


def extract_room_and_capacity(full_text: str) -> tuple:
    room_match = re.search(r"Room\s*:\s*(\S+)", full_text)
    room = room_match.group(1).strip() if room_match else None

    total_cap = None
    cap_match = re.search(r"Capacity\s*:\s*(\d+)", full_text, re.IGNORECASE)
    if cap_match:
        total_cap = int(cap_match.group(1))

    pc_section_match = re.search(
        r"(?:KEYBOARD\s*&\s*MOUSE|PC\s+NO\.)(.*?)Equipment\s*:",
        full_text,
        re.DOTALL | re.IGNORECASE,
    )

    capacity = None
    if pc_section_match:
        section_text = pc_section_match.group(1)
        nums_standalone = re.findall(r"^\s*(\d{1,3})\s*$", section_text, re.MULTILINE)
        nums_standalone = [n for n in nums_standalone if n != "000"]
        nums_inline = re.findall(r"^\s*(\d{1,2})\s+(?:Intel|AMD)", section_text, re.MULTILINE)
        all_nums = nums_standalone + nums_inline
        if all_nums:
            capacity = max(int(n) for n in all_nums)

    if total_cap:
        if not capacity or capacity < total_cap * 0.80:
            capacity = total_cap

    return room, capacity


EQUIPMENT_LABELS = [
    "CISCO SWITCH HUB", "CISCO ROUTER", "SWITCH HUB", "INTERACTIVEBOARD",
    "INTERACTIVE BOARD", "UPS", "PRINTER", "ROUTER", "ACCESS POINT",
    "PROJECTOR", "AIR CONDITIONER", "AIRCON", "CCTV", "TV",
    "WHITEBOARD", "SERVER", "ARDUINO KIT",
]

DEVICE_RE = re.compile(r"^\((\d+)\)\s*(.+?)$")


def _split_by_labels(line: str) -> list:
    label_pattern = "|".join(
        re.escape(lbl) for lbl in sorted(EQUIPMENT_LABELS, key=len, reverse=True)
    )
    tokens = re.split(rf"({label_pattern})\s*:", line, flags=re.IGNORECASE)
    pairs = []
    i = 1
    while i < len(tokens) - 1:
        label = tokens[i].strip().upper()
        value = tokens[i + 1].strip() if i + 1 < len(tokens) else ""
        pairs.append((label, value))
        i += 2
    return pairs


def parse_equipment_section(equipment_text: str) -> list:
    items = []
    continuation_label = None
    for raw_line in equipment_text.splitlines():
        line = clean_spaces(raw_line)
        if not line:
            continue
        pairs = _split_by_labels(line)
        if pairs:
            label_pattern = "|".join(
                re.escape(lbl) for lbl in sorted(EQUIPMENT_LABELS, key=len, reverse=True)
            )
            split_parts = re.split(rf"(?:{label_pattern})\s*:", line, maxsplit=1, flags=re.IGNORECASE)
            pre_label_text = split_parts[0]
            continuation = re.sub(r"^\s*:\s*", "", pre_label_text).strip()
            if continuation and continuation_label:
                _parse_device_entries(continuation, continuation_label, items)
            for label, value_str in pairs:
                _parse_device_entries(value_str, label, items)
            continuation_label = pairs[0][0]
        else:
            continuation = re.sub(r"^\s*:\s*", "", line).strip()
            if continuation and continuation_label:
                _parse_device_entries(continuation, continuation_label, items)
    return items


def _parse_device_entries(text: str, label: str, items: list) -> None:
    text = text.strip()
    if not text:
        return
    m = DEVICE_RE.match(text)
    if m:
        count = int(m.group(1))
        device_name = clean_spaces(m.group(2))
    else:
        count = 1
        device_name = clean_spaces(text)
    if device_name:
        items.append({"name": label, "count": count, "device_name": device_name})


def extract_software(software_text: str) -> list:
    software = []
    for raw in software_text.split(","):
        entry = clean_spaces(raw)
        entry = re.sub(r"^version\s+", "", entry, flags=re.IGNORECASE).strip()
        if entry:
            software.append({"name": entry})
    return software


def extract_equipment_pdf(pdf_path) -> dict:
    pdf_path = Path(pdf_path)
    pages_text = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            text = page.extract_text() or ""
            pages_text.append(text)

    raw_text = "\n".join(pages_text)
    full_text = normalize_pdf_text(raw_text)

    room, pc_count = extract_room_and_capacity(full_text)
    if not room:
        room = pdf_path.stem

    items = []
    if pc_count:
        items.append({"name": "PC", "count": pc_count})

    equip_match = re.search(
        r"Equipment\s*:(.*?)Software\s+Installed\s*:",
        full_text, re.DOTALL | re.IGNORECASE,
    )
    if equip_match:
        items.extend(parse_equipment_section(equip_match.group(1)))

    software = []
    soft_match = re.search(
        r"Software\s+Installed\s*:(.*?)(?:Remarks\s*:|Prepared\s+by\s*:|$)",
        full_text, re.DOTALL | re.IGNORECASE,
    )
    if soft_match:
        software = extract_software(soft_match.group(1))

    return {room: {"items": items, "software_installed": software}}


def process_equipment_pdfs(input_folder, output_folder):
    print(f"Scanning folder: '{input_folder}' for PDFs...")
    pdf_files = glob.glob(os.path.join(input_folder, '*.pdf'))

    if not pdf_files:
        print(f"No PDF files found in '{input_folder}'. Please check the folder.")
        return

    print(f"Found {len(pdf_files)} PDF files. Starting extraction...\n")
    os.makedirs(output_folder, exist_ok=True)
    combined = {}

    for pdf_path_str in pdf_files:
        pdf_path = Path(pdf_path_str)
        print(f"Processing: {pdf_path.name}")
        try:
            result = extract_equipment_pdf(pdf_path)
            combined.update(result)
            for room_key, room_data in result.items():
                out_file = Path(output_folder) / f"{room_key}.json"
                out_file.write_text(
                    json.dumps({room_key: room_data}, indent=4, ensure_ascii=False),
                    encoding="utf-8"
                )
                print(f"  -> Saved {out_file}")
        except Exception as exc:
            print(f"  ERROR: {exc}")

    combined_file = Path(output_folder) / "result.json"
    combined_file.write_text(
        json.dumps(combined, indent=4, ensure_ascii=False), encoding="utf-8"
    )
    print(f"\nCombined file saved: {combined_file}")
    print(f"Done! {len(combined)} room(s) processed.")


# ==========================================
# MODULE 3: GET TEACHERS
# ==========================================
def extract_teacher_names(input_folder, output_folder):
    print(f"Scanning JSON files in: {input_folder}...")
    teacher_list = set()

    if not os.path.exists(input_folder):
        print(f"Error: Folder not found at {input_folder}")
        return

    files_processed = 0
    for filename in os.listdir(input_folder):
        if filename.endswith('.json'):
            file_full_path = os.path.join(input_folder, filename)
            try:
                with open(file_full_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)

                for room_key in data:
                    room_data = data[room_key]
                    if isinstance(room_data, dict):
                        for day in room_data:
                            schedule_list = room_data[day]
                            if isinstance(schedule_list, list):
                                for class_info in schedule_list:
                                    instructor = class_info.get('instructor', '').strip()
                                    if instructor and instructor.upper() not in ["TBA", "N/A", ""]:
                                        teacher_list.add(instructor)

                files_processed += 1
            except Exception as e:
                print(f"  Skipping {filename} due to error: {e}")

    sorted_teachers = sorted(list(teacher_list))

    os.makedirs(output_folder, exist_ok=True)
    output_file = os.path.join(output_folder, "Teachers.json")
    try:
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(sorted_teachers, f, indent=4)
        print("-" * 30)
        print(f"SUCCESS!")
        print(f"JSON files scanned: {files_processed}")
        print(f"Unique teachers found: {len(sorted_teachers)}")
        print(f"Saved to: {output_file}")
        print("-" * 30)
    except Exception as e:
        print(f"Error saving: {e}")


# ==========================================
# MAIN UI APPLICATION
# ==========================================
COLORS = {
    "bg":        "#1E1E2E",
    "sidebar":   "#181825",
    "panel":     "#242436",
    "accent":    "#CBA6F7",   # mauve
    "green":     "#A6E3A1",
    "blue":      "#89B4FA",
    "yellow":    "#F9E2AF",
    "red":       "#F38BA8",
    "subtext":   "#BAC2DE",
    "text":      "#CDD6F4",
    "muted":     "#585B70",
    "entry_bg":  "#313244",
    "btn_hover": "#B4BEFE",
}

NAV_ITEMS = [
    ("📅  Schedule Extractor", "schedule"),
    ("🖥️  Equipment Extractor", "equipment"),
    ("👩‍🏫  Get Teachers", "teachers"),
]


class SaanSaUdDApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Saan sa UdD — Multi-Tool")
        self.root.geometry("820x560")
        self.root.resizable(False, False)
        self.root.configure(bg=COLORS["bg"])

        self.active_tab = tk.StringVar(value="schedule")
        self.frames = {}
        self.nav_buttons = {}
        self._build_layout()

    # ------------------------------------------------------------------
    def _build_layout(self):
        # ── Sidebar ──────────────────────────────────────────────────
        sidebar = tk.Frame(self.root, bg=COLORS["sidebar"], width=210)
        sidebar.pack(side=tk.LEFT, fill=tk.Y)
        sidebar.pack_propagate(False)

        # Logo area
        logo_frame = tk.Frame(sidebar, bg=COLORS["sidebar"])
        logo_frame.pack(fill=tk.X, padx=16, pady=(22, 6))
        tk.Label(
            logo_frame, text="Saan sa UdD", bg=COLORS["sidebar"],
            fg=COLORS["accent"], font=("Segoe UI", 14, "bold")
        ).pack(anchor="w")
        tk.Label(
            logo_frame, text="Multi-Tool v1.0", bg=COLORS["sidebar"],
            fg=COLORS["muted"], font=("Segoe UI", 8)
        ).pack(anchor="w")

        tk.Frame(sidebar, bg=COLORS["muted"], height=1).pack(fill=tk.X, padx=16, pady=10)

        # Nav buttons
        for label, key in NAV_ITEMS:
            btn = tk.Label(
                sidebar, text=label, bg=COLORS["sidebar"],
                fg=COLORS["subtext"], font=("Segoe UI", 10),
                anchor="w", padx=18, pady=10, cursor="hand2"
            )
            btn.pack(fill=tk.X, padx=8)
            btn.bind("<Button-1>", lambda e, k=key: self._switch_tab(k))
            btn.bind("<Enter>", lambda e, b=btn: b.config(fg=COLORS["text"]))
            btn.bind("<Leave>", lambda e, b=btn, k2=key: self._restore_nav_color(b, k2))
            self.nav_buttons[key] = btn

        # ── Main panel ───────────────────────────────────────────────
        self.main_frame = tk.Frame(self.root, bg=COLORS["bg"])
        self.main_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # Build each page
        self.frames["schedule"] = self._build_tool_page(
            "schedule",
            "📅  Schedule Extractor",
            "Select a folder of room schedule PDFs and extract them into JSON.",
            "PDF Input Folder",
            "JSON Output Folder",
            self._run_schedule,
            COLORS["blue"],
        )
        self.frames["equipment"] = self._build_tool_page(
            "equipment",
            "🖥️  Equipment Extractor",
            "Select a folder of lab inventory PDFs and extract equipment data into JSON.",
            "PDF Input Folder",
            "JSON Output Folder",
            self._run_equipment,
            COLORS["green"],
        )
        self.frames["teachers"] = self._build_tool_page(
            "teachers",
            "👩‍🏫  Get Teachers",
            "Select a folder of schedule JSON files and extract all unique teacher names.",
            "JSON Input Folder\n(from Schedule Extractor)",
            "JSON Output Folder",
            self._run_teachers,
            COLORS["yellow"],
        )

        self._switch_tab("schedule")

    # ------------------------------------------------------------------
    def _build_tool_page(self, key, title, subtitle, in_label, out_label, run_fn, accent_color):
        frame = tk.Frame(self.main_frame, bg=COLORS["bg"])

        # Header
        header = tk.Frame(frame, bg=COLORS["panel"])
        header.pack(fill=tk.X)
        inner_h = tk.Frame(header, bg=COLORS["panel"])
        inner_h.pack(fill=tk.X, padx=28, pady=18)
        tk.Label(inner_h, text=title, bg=COLORS["panel"], fg=accent_color,
                 font=("Segoe UI", 15, "bold")).pack(anchor="w")
        tk.Label(inner_h, text=subtitle, bg=COLORS["panel"], fg=COLORS["subtext"],
                 font=("Segoe UI", 9), wraplength=530, justify="left").pack(anchor="w", pady=(3, 0))

        # Body
        body = tk.Frame(frame, bg=COLORS["bg"])
        body.pack(fill=tk.BOTH, expand=True, padx=28, pady=20)

        # Input path
        in_path_var = tk.StringVar(value=os.path.abspath("."))
        self._folder_row(body, in_label, in_path_var, 0, accent_color)

        # Output path
        out_path_var = tk.StringVar(value=os.path.abspath("."))
        self._folder_row(body, out_label, out_path_var, 1, accent_color)

        # Run button
        run_btn = tk.Button(
            body, text="▶   Start Processing",
            bg=accent_color, fg=COLORS["bg"],
            font=("Segoe UI", 11, "bold"),
            relief=tk.FLAT, padx=20, pady=8, cursor="hand2",
            command=lambda: self._start_thread(run_fn, in_path_var, out_path_var, run_btn),
        )
        run_btn.grid(row=2, column=0, columnspan=3, pady=(16, 8), sticky="w")

        # Log
        tk.Label(body, text="Progress Log", bg=COLORS["bg"],
                 fg=COLORS["muted"], font=("Segoe UI", 8, "bold")).grid(
            row=3, column=0, columnspan=3, sticky="w", pady=(6, 2))

        log_box = scrolledtext.ScrolledText(
            body, width=70, height=11,
            state=tk.DISABLED, bg=COLORS["panel"],
            fg=COLORS["text"], font=("Consolas", 9),
            insertbackground=COLORS["text"], relief=tk.FLAT,
            borderwidth=0, highlightthickness=1,
            highlightbackground=COLORS["muted"],
        )
        log_box.grid(row=4, column=0, columnspan=3, sticky="nsew")

        body.grid_rowconfigure(4, weight=1)
        body.grid_columnconfigure(1, weight=1)

        # Store refs
        frame._in_path_var = in_path_var
        frame._out_path_var = out_path_var
        frame._run_btn = run_btn
        frame._log_box = log_box
        frame._accent = accent_color

        return frame

    def _folder_row(self, parent, label_text, var, row, accent):
        tk.Label(parent, text=label_text, bg=COLORS["bg"], fg=COLORS["subtext"],
                 font=("Segoe UI", 9, "bold"), justify="left").grid(
            row=row, column=0, sticky="w", pady=5, padx=(0, 10))

        entry = tk.Entry(parent, textvariable=var, bg=COLORS["entry_bg"],
                         fg=COLORS["text"], insertbackground=COLORS["text"],
                         relief=tk.FLAT, font=("Segoe UI", 9),
                         highlightthickness=1, highlightbackground=COLORS["muted"])
        entry.grid(row=row, column=1, sticky="ew", ipady=5, padx=(0, 8))

        browse_btn = tk.Button(
            parent, text="Browse",
            bg=COLORS["entry_bg"], fg=accent,
            font=("Segoe UI", 9), relief=tk.FLAT,
            padx=10, cursor="hand2",
            command=lambda: self._browse(var),
        )
        browse_btn.grid(row=row, column=2, ipady=4)

    # ------------------------------------------------------------------
    def _switch_tab(self, key):
        for k, frame in self.frames.items():
            frame.pack_forget()

        for k, btn in self.nav_buttons.items():
            if k == key:
                btn.config(fg=self.frames[k]._accent,
                           bg=COLORS["bg"])
            else:
                btn.config(fg=COLORS["subtext"], bg=COLORS["sidebar"])

        self.frames[key].pack(fill=tk.BOTH, expand=True)
        self.active_tab.set(key)

    def _restore_nav_color(self, btn, key):
        if self.active_tab.get() != key:
            btn.config(fg=COLORS["subtext"])

    def _browse(self, var):
        folder = filedialog.askdirectory(initialdir=var.get(), title="Select Folder")
        if folder:
            var.set(folder)

    # ------------------------------------------------------------------
    def _start_thread(self, run_fn, in_var, out_var, run_btn):
        frame = self.frames[self.active_tab.get()]
        log_box = frame._log_box
        accent = frame._accent

        log_box.config(state=tk.NORMAL)
        log_box.delete(1.0, tk.END)
        log_box.config(state=tk.DISABLED)

        run_btn.config(state=tk.DISABLED, text="⏳  Processing...", bg=COLORS["muted"])
        old_stdout = sys.stdout
        sys.stdout = PrintRedirector(log_box)

        def worker():
            try:
                run_fn(in_var.get(), out_var.get())
                self.root.after(0, lambda: messagebox.showinfo("Done", "Processing completed successfully!"))
            except Exception as e:
                self.root.after(0, lambda: messagebox.showerror("Error", str(e)))
            finally:
                sys.stdout = old_stdout
                self.root.after(0, lambda: run_btn.config(
                    state=tk.NORMAL, text="▶   Start Processing", bg=accent
                ))

        threading.Thread(target=worker, daemon=True).start()

    # ------------------------------------------------------------------
    def _run_schedule(self, in_path, out_path):
        process_schedule_pdfs(in_path, out_path)

    def _run_equipment(self, in_path, out_path):
        process_equipment_pdfs(in_path, out_path)

    def _run_teachers(self, in_path, out_path):
        extract_teacher_names(in_path, out_path)


# ==========================================
# ENTRY POINT
# ==========================================
if __name__ == "__main__":
    root = tk.Tk()
    app = SaanSaUdDApp(root)
    root.mainloop()
