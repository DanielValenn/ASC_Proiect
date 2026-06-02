import tkinter as tk
from tkinter import messagebox, scrolledtext
import re
import os
import pandas as pd


class SEQProcessor:
    def __init__(self, csv_path="Microprogram.xlsx - Microprogram.csv"):
        self.instructions = {}
        self.csv_path = csv_path
        self.load_opcodes_from_csv()

        self.registers = {f"R{i}": 0 for i in range(16)}
        self.IR = 0
        self.IC_PC = 0
        self.T = 0
        self.IBR = 0
        self.SBUS = 0
        self.DBUS = 0
        self.RBUS = 0
        self.ALU_Operation = "NONE"
        self.ALU_Result = 0
        self.flags = {"Z": 0, "S": 0}
        self.stack = []
        self.labels = {}

        self.prepared_instructions = []
        self.current_step_index = 0

    def load_opcodes_from_csv(self):
        fallback_opcodes = {
            "MOV": 30, "ADD": 31, "SUB": 32, "CMP": 33, "INC": 39, "DEC": 40,
            "AND": 34, "OR": 35, "XOR": 36, "CLR": 37, "NEG": 38,
            "ASL": 41, "ASR": 42, "LSR": 43, "ROL": 44, "ROR": 45, "RLC": 46, "RRC": 47,
            "PUSH": 48, "POP": 49, "RET": 110, "IRET": 112,
            "BEQ": 56, "BNE": 58, "BMI": 60, "BPL": 62, "BCS": 64, "BCC": 66, "BVS": 68, "BVC": 70,
            "JMP": 72, "CALL": 74, "CLC": 90, "SEC": 92, "NOP": 94, "HALT": 96, "EI": 98, "DI": 100
        }
        if not os.path.exists(self.csv_path):
            self.instructions = fallback_opcodes
            return
        try:
            df = pd.read_csv(self.csv_path)
            for _, row in df.iterrows():
                if 'Eticheta' in row and pd.notna(row['Eticheta']):
                    label = str(row['Eticheta']).strip()
                    if ":" in label:
                        mnemonic = label.split(":")[0].strip().upper()
                        if mnemonic and not "_" in mnemonic and not " " in mnemonic:
                            mpm_address = row['Microadresa MPM (decimal)']
                            if pd.notna(mpm_address):
                                self.instructions[mnemonic] = int(mpm_address)
            for k, v in fallback_opcodes.items():
                if k not in self.instructions: self.instructions[k] = v
        except:
            self.instructions = fallback_opcodes

    def reset_hardware(self):
        for reg in self.registers: self.registers[reg] = 0
        self.IR = 0
        self.IC_PC = 0
        self.T = 0
        self.IBR = 0
        self.SBUS = 0
        self.DBUS = 0
        self.RBUS = 0
        self.ALU_Operation = "NONE"
        self.ALU_Result = 0
        self.flags = {"Z": 0, "S": 0}
        self.stack = []

    def prepare_program(self, code):
        self.reset_hardware()
        self.labels = {}
        self.prepared_instructions = []
        self.current_step_index = 0

        raw_lines = code.split('\n')
        clean_lines_info = []

        current_addr = 0
        for i, line in enumerate(raw_lines):
            clean_line = line.split(';')[0].strip()
            if not clean_line: continue

            if ":" in clean_line:
                label, instr = clean_line.split(":", 1)
                self.labels[label.strip().upper()] = current_addr
                if instr.strip():
                    clean_lines_info.append((instr.strip(), i + 1))
                    current_addr += 1
            else:
                clean_lines_info.append((clean_line, i + 1))
                current_addr += 1

        self.prepared_instructions = clean_lines_info
        return len(self.prepared_instructions) > 0

    def execute_single_step(self):
        if self.current_step_index >= len(self.prepared_instructions):
            return "FINISHED", None

        line_text, original_line_num = self.prepared_instructions[self.current_step_index]
        tokens = re.split(r'[,\s]+', line_text)
        mnemonic = tokens[0].upper()

        if mnemonic not in self.instructions:
            return "ERROR", f"Sintaxă invalidă la linia {original_line_num}: '{mnemonic}' necunoscut."

        opcode = self.instructions[mnemonic]
        instr_val = (opcode << 8)
        self.IC_PC = self.current_step_index

        try:
            if mnemonic.startswith("B") or mnemonic in ["JMP", "CALL"]:
                target = tokens[1].upper()
                addr = self.labels.get(target, 0)
                self.SBUS = addr
                self.ALU_Operation = "PASS_S"
                self.ALU_Result = addr
                self.RBUS = addr
                instr_val |= (addr & 0xFF)

                take_jump = False
                if mnemonic == "JMP" or mnemonic == "CALL":
                    take_jump = True
                elif mnemonic == "BEQ" and self.flags["Z"] == 1:
                    take_jump = True
                elif mnemonic == "BNE" and self.flags["Z"] == 0:
                    take_jump = True
                elif mnemonic == "BMI" and self.flags["S"] == 1:
                    take_jump = True
                elif mnemonic == "BPL" and self.flags["S"] == 0:
                    take_jump = True

                if take_jump:
                    self.current_step_index = addr
                    self.IR = instr_val
                    self.IBR = instr_val
                    return "OK", line_text

            elif mnemonic in ["MOV", "ADD", "SUB", "CMP", "AND", "OR", "XOR"]:
                rd, rs = tokens[1].upper(), tokens[2].upper()
                self.SBUS = self.registers[rd]
                self.DBUS = self.registers[rs] if rs in self.registers else int(rs) & 0xFF
                self.ALU_Operation = mnemonic

                if mnemonic == "MOV":
                    self.ALU_Result = self.DBUS
                    self.registers[rd] = self.ALU_Result
                elif mnemonic == "ADD":
                    self.ALU_Result = (self.SBUS + self.DBUS) & 0xFFFF
                    self.registers[rd] = self.ALU_Result
                elif mnemonic in ["SUB", "CMP"]:
                    self.ALU_Result = (self.SBUS - self.DBUS) & 0xFFFF
                    if mnemonic == "SUB": self.registers[rd] = self.ALU_Result
                    self.update_flags(self.ALU_Result)

                self.RBUS = self.ALU_Result
                instr_val |= (int(rd[1:]) << 4) | (int(rs[1:]) if rs in self.registers else 0)

            elif mnemonic in ["INC", "DEC", "PUSH", "POP"]:
                rd = tokens[1].upper()
                if rd not in self.registers: return "ERROR", f"Registru invalid '{rd}' la linia {original_line_num}."

                self.SBUS = self.registers[rd]
                self.ALU_Operation = mnemonic

                if mnemonic == "INC":
                    self.ALU_Result = (self.SBUS + 1) & 0xFFFF
                    self.registers[rd] = self.ALU_Result
                    self.update_flags(self.ALU_Result)
                elif mnemonic == "DEC":
                    self.ALU_Result = (self.SBUS - 1) & 0xFFFF
                    self.registers[rd] = self.ALU_Result
                    self.update_flags(self.ALU_Result)
                elif mnemonic == "PUSH":
                    self.ALU_Result = self.SBUS
                    self.stack.append(self.registers[rd])
                elif mnemonic == "POP":
                    self.ALU_Result = self.stack.pop() if self.stack else 0
                    self.registers[rd] = self.ALU_Result

                self.RBUS = self.ALU_Result
                instr_val |= (int(rd[1:]) << 4)

            elif mnemonic == "HALT":
                self.ALU_Operation = "HALT"
                self.ALU_Result = 0
                self.IR = instr_val
                self.IBR = instr_val
                self.current_step_index = len(self.prepared_instructions)
                return "HALT", line_text

            self.IR = instr_val
            self.IBR = instr_val
            self.current_step_index += 1
            return "OK", line_text

        except Exception as e:
            return "ERROR", f"Eroare la linia {original_line_num}: {str(e)}"

    def update_flags(self, value):
        value &= 0xFFFF
        self.flags["Z"] = 1 if value == 0 else 0
        self.flags["S"] = 1 if value & 0x8000 else 0


class App:
    def __init__(self, root):
        self.root = root
        self.root.title("🎨 SEQ Hardware Core Architecture Simulator")
        self.root.geometry("820x600")
        self.root.configure(bg="#F3F4F6")
        self.proc = SEQProcessor()

        # Stiluri de Culori
        self.COLOR_PRIMARY = "#3B82F6"
        self.COLOR_SUCCESS = "#10B981"
        self.COLOR_DANGER = "#EF4444"
        self.COLOR_DARK_BG = "#111827"

        # --- UI STRUCTURA ---
        # Container Principal
        main_container = tk.Frame(root, bg="#F3F4F6")
        main_container.pack(fill=tk.BOTH, expand=True, padx=15, pady=15)

        # Zona din stanga
        left_panel = tk.Frame(main_container, bg="#F3F4F6")
        left_panel.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))

        tk.Label(left_panel, text="📝 EDITOR COD SURSĂ (ASM)", font=("Segoe UI", 10, "bold"), fg="#4B5563",
                 bg="#F3F4F6").pack(anchor="w", pady=(0, 5))

        # Editor text
        self.txt_in = scrolledtext.ScrolledText(left_panel, width=42, height=20, font=("Consolas", 11), bd=1,
                                                relief=tk.SOLID, bg="#FFFFFF", fg="#1F2937", insertbackground="black")
        self.txt_in.pack(fill=tk.BOTH, expand=True)

        demo_code = "MOV R1, 15\nMOV R2, 10\nSUB R1, R2\nINC R1\nHALT"
        self.txt_in.insert("1.0", demo_code)
        self.txt_in.tag_config("current_line", background="#FEF08A", foreground="#000000")  # Evidențiere galben discret

        # butoane
        btn_frame = tk.Frame(left_panel, bg="#F3F4F6")
        btn_frame.pack(pady=15, fill=tk.X)

        self.btn_load = tk.Button(btn_frame, text="1. Încarcă Cod", command=self.load_program, bg=self.COLOR_PRIMARY,
                                  fg="white", font=("Segoe UI", 10, "bold"), relief=tk.FLAT, cursor="hand2", padx=10,
                                  pady=5)
        self.btn_load.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 5))

        self.btn_step = tk.Button(btn_frame, text="2. Pas Următor", command=self.step_program, bg=self.COLOR_SUCCESS,
                                  fg="white", font=("Segoe UI", 10, "bold"), relief=tk.FLAT, cursor="hand2",
                                  state=tk.DISABLED, padx=10, pady=5)
        self.btn_step.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=5)

        self.btn_reset = tk.Button(btn_frame, text="Reset", command=self.reset_all, bg=self.COLOR_DANGER, fg="white",
                                   font=("Segoe UI", 10, "bold"), relief=tk.FLAT, cursor="hand2", padx=10, pady=5)
        self.btn_reset.pack(side=tk.LEFT, expand=True, fill=tk.X, padx=(5, 0))

        # Status Bar / Caseta de info jos
        self.lbl_status = tk.Label(left_panel, text="Sistem pregătit. Introduceți codul și apăsați 'Încarcă Cod'.",
                                   font=("Segoe UI", 9, "italic"), bg="#E5E7EB", fg="#374151", height=2, bd=1,
                                   relief=tk.SOLID)
        self.lbl_status.pack(fill=tk.X, pady=(5, 0))

        # Zona din DREAPTA: Monitorizare Componente Fizice (Dark Mode)
        right_panel = tk.Frame(main_container, bg="#F3F4F6")
        right_panel.pack(side=tk.RIGHT, fill=tk.BOTH)

        tk.Label(right_panel, text="💻 TIMP REAL CALE DE DATE (SEQ)", font=("Segoe UI", 10, "bold"), fg="#4B5563",
                 bg="#F3F4F6").pack(anchor="w", pady=(0, 5))

        self.hw_display = tk.Text(right_panel, width=45, height=27, font=("Consolas", 10), bg=self.COLOR_DARK_BG,
                                  fg="#E5E7EB", bd=0, padx=10, pady=10)
        self.hw_display.pack(fill=tk.BOTH, expand=True)

        self.update_hardware_view()

    def update_hardware_view(self):
        self.hw_display.delete("1.0", "end")

        # 1. Magistrale
        self.hw_display.insert("end", " ┌──────────────────────────────────────┐\n", "border")
        self.hw_display.insert("end", " │      MAGISTRALE INTERNE (BUSES)      │\n", "header")
        self.hw_display.insert("end", " └──────────────────────────────────────┘\n", "border")
        self.hw_display.insert("end", f"  S BUS (Sursă)      ➔ 0x{self.proc.SBUS:04X} ({self.proc.SBUS})\n", "bus")
        self.hw_display.insert("end", f"  D BUS (Destinație) ➔ 0x{self.proc.DBUS:04X} ({self.proc.DBUS})\n", "bus")
        self.hw_display.insert("end", f"  R BUS (Rezultat)   ➔ 0x{self.proc.RBUS:04X} ({self.proc.RBUS})\n\n", "bus")

        # 2. ALU si Steaguri
        self.hw_display.insert("end", " ┌──────────────────────────────────────┐\n", "border")
        self.hw_display.insert("end", " │         BLOC UAL (ALU) & FLAGS       │\n", "header")
        self.hw_display.insert("end", " └──────────────────────────────────────┘\n", "border")
        self.hw_display.insert("end", f"  Operație curentă  ➔ {self.proc.ALU_Operation}\n")
        self.hw_display.insert("end", f"  Rezultat ALU      ➔ 0x{self.proc.ALU_Result:04X}\n")
        flags_str = f"Z={self.proc.flags['Z']}  S={self.proc.flags['S']}"
        self.hw_display.insert("end", f"  Steaguri Stare    ➔ [ {flags_str} ]\n\n", "highlight")

        # 3. Registre Speciale
        self.hw_display.insert("end", " ┌──────────────────────────────────────┐\n", "border")
        self.hw_display.insert("end", " │     REGISTRE DE CONTROL (SPECIAL)    │\n", "header")
        self.hw_display.insert("end", " └──────────────────────────────────────┘\n", "border")
        self.hw_display.insert("end", f"  IR  (Instruction Reg) ➔ 0x{self.proc.IR:04X}\n")
        self.hw_display.insert("end", f"  IBR (Instruction Buf) ➔ 0x{self.proc.IBR:04X}\n")
        self.hw_display.insert("end", f"  IC  (Instruction Ctr) ➔ 0x{self.proc.IC_PC:04X}\n")
        self.hw_display.insert("end", f"  T   (Temporary Reg)   ➔ 0x{self.proc.T:04X}\n\n")

        # 4. Registre Generale
        self.hw_display.insert("end", " ┌──────────────────────────────────────┐\n", "border")
        self.hw_display.insert("end", " │        REGISTRE GENERALE (GPR)       │\n", "header")
        self.hw_display.insert("end", " └──────────────────────────────────────┘\n", "border")
        for i in range(0, 16, 2):
            r1, r2 = f"R{i}", f"R{i + 1}"
            val1, val2 = self.proc.registers[r1], self.proc.registers[r2]
            line = f"  {r1.ljust(3)}: {val1:04X} ({str(val1).ljust(4)}) │ {r2.ljust(3)}: {val2:04X} ({str(val2).ljust(4)})\n"
            self.hw_display.insert("end", line)

        # stiluri
        self.hw_display.tag_config("header", foreground="#3B82F6", font=("Consolas", 10, "bold"))
        self.hw_display.tag_config("border", foreground="#4B5563")
        self.hw_display.tag_config("bus", foreground="#10B981")
        self.hw_display.tag_config("highlight", foreground="#F59E0B", font=("Consolas", 10, "bold"))

    def highlight_line(self, line_num):
        self.txt_in.tag_remove("current_line", "1.0", "end")
        start = f"{line_num}.0"
        end = f"{line_num}.end"
        self.txt_in.tag_add("current_line", start, end)
        self.txt_in.see(start)

    def load_program(self):
        code = self.txt_in.get("1.0", "end")
        has_content = self.proc.prepare_program(code)

        if has_content:
            self.btn_step.config(state=tk.NORMAL, bg=self.COLOR_SUCCESS)
            first_line_num = self.proc.prepared_instructions[0][1]
            self.highlight_line(first_line_num)
            self.update_hardware_view()
            self.lbl_status.config(text="✔ Cod asamblat cu succes! Apasă 'Pas Următor' pentru a executa.", fg="#047857")
        else:
            self.lbl_status.config(text="❌ Eroare: Nu s-a detectat cod valid.", fg="#B91C1C")

    def step_program(self):
        status, info = self.proc.execute_single_step()

        if status == "ERROR":
            self.lbl_status.config(text=f"❌ {info}", fg="#B91C1C")
            self.btn_step.config(state=tk.DISABLED, bg="#9CA3AF")
            return

        self.update_hardware_view()

        if status == "HALT":
            self.txt_in.tag_remove("current_line", "1.0", "end")
            self.lbl_status.config(text="🏁 Execuție oprită complet prin instrucțiunea HALT.", fg="#1E3A8A")
            self.btn_step.config(state=tk.DISABLED, bg="#9CA3AF")
            return

        if status == "FINISHED" or self.proc.current_step_index >= len(self.proc.prepared_instructions):
            self.txt_in.tag_remove("current_line", "1.0", "end")
            self.lbl_status.config(text="✔ S-a ajuns la finalul liniilor de cod.", fg="#047857")
            self.btn_step.config(state=tk.DISABLED, bg="#9CA3AF")
            return

        # bara de status
        self.lbl_status.config(text=f"➔ Executat cu succes: {info}", fg="#1E40AF")

        next_line_num = self.proc.prepared_instructions[self.proc.current_step_index][1]
        self.highlight_line(next_line_num)

    def reset_all(self):
        self.proc.reset_hardware()
        self.proc.prepared_instructions = []
        self.proc.current_step_index = 0
        self.txt_in.tag_remove("current_line", "1.0", "end")
        self.btn_step.config(state=tk.DISABLED, bg="#9CA3AF")
        self.update_hardware_view()
        self.txt_in.delete("1.0", "end")
        self.lbl_status.config(text="Sistem resetat. Introduceți codul și apăsați 'Încarcă Cod'.", fg="#374151")


if __name__ == "__main__":
    root = tk.Tk()
    root.geometry("820x600")
    try:
        root.tk.call('tk_setPalette', 'background', '#F3F4F6', 'foreground', 'black')
    except:
        pass
    app = App(root)
    root.mainloop()