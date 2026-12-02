import re
import threading
import tkinter as tk
from tkinter import ttk, scrolledtext
import serial
import serial.tools.list_ports

REGEX_TRAME = re.compile(r"led\s*=\s*(\d+),\s*counter\s*=\s*(\d+)")

class SerialMonitorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Moniteur Série - Basys 3 I2C")
        self.ser = None
        self.running = False

        # --- Barre de connexion ---
        top = ttk.Frame(root, padding=10)
        top.pack(fill="x")

        ttk.Label(top, text="Port COM :").pack(side="left")
        self.port_var = tk.StringVar()
        self.combo_port = ttk.Combobox(top, textvariable=self.port_var, width=12)
        self.combo_port.pack(side="left", padx=5)
        self.refresh_ports()

        ttk.Label(top, text="Baud rate :").pack(side="left", padx=(8, 0))
        self.baud_var = tk.StringVar(value="115200")
        self.combo_baud = ttk.Combobox(
            top,
            textvariable=self.baud_var,
            values=["9600", "19200", "38400", "57600", "115200", "230400", "460800", "921600"],
            width=10,
        )
        self.combo_baud.pack(side="left", padx=5)

        self.btn_refresh = ttk.Button(top, text="Rafraîchir", command=self.refresh_ports)
        self.btn_refresh.pack(side="left", padx=3)
        self.btn_conn = ttk.Button(top, text="Connecter", command=self.toggle_connection)
        self.btn_conn.pack(side="left", padx=5)

        # --- Valeurs décodées ---
        info = ttk.LabelFrame(root, text="Données extraites de la trame", padding=10)
        info.pack(fill="x", padx=10, pady=5)

        self.lbl_counter = ttk.Label(info, text="Compteur : --", font=("Segoe UI", 14, "bold"))
        self.lbl_counter.pack(anchor="w")
        self.lbl_led = ttk.Label(info, text="LEDs : -- (0x0000)", font=("Segoe UI", 12))
        self.lbl_led.pack(anchor="w")
        self.lbl_bytes = ttk.Label(info, text="Trame 4 octets : -- -- -- --", font=("Consolas", 11))
        self.lbl_bytes.pack(anchor="w")

        # --- 16 voyants LED ---
        led_frame = ttk.Frame(info)
        led_frame.pack(pady=8)
        self.canvas = tk.Canvas(led_frame, width=480, height=36)
        self.canvas.pack()
        self.led_circles = []
        for i in range(16):  # LED15 à gauche -> LED0 à droite (comme la Basys 3)
            x = 15 + i * 29
            c = self.canvas.create_oval(x, 6, x + 20, 26, fill="#444", outline="#222")
            self.led_circles.append(c)

        # --- Console des trames brutes ---
        self.log_frame = ttk.LabelFrame(root, text="Trames reçues (déconnecté)", padding=8)
        self.log_frame.pack(fill="both", expand=True, padx=10, pady=8)
        self.log = scrolledtext.ScrolledText(self.log_frame, height=12, font=("Consolas", 10), state="disabled")
        self.log.pack(fill="both", expand=True)

        root.protocol("WM_DELETE_WINDOW", self.on_close)

    def refresh_ports(self):
        current = self.port_var.get().strip()
        ports = [p.device for p in serial.tools.list_ports.comports()]
        self.combo_port["values"] = ports
        if current and current in ports:
            self.port_var.set(current)
        elif ports:
            self.port_var.set(ports[0])

    def toggle_connection(self):
        if not self.running:
            port = self.port_var.get().strip()
            if not port:
                self.append_log("[ERREUR] Sélectionnez ou saisissez un port COM.")
                return
            try:
                baud = int(self.baud_var.get().strip())
                if baud <= 0:
                    raise ValueError
            except ValueError:
                self.append_log("[ERREUR] Baud rate invalide (ex: 9600 ou 115200).")
                return
            try:
                self.ser = serial.Serial(port, baudrate=baud, timeout=0.5)
                self.running = True
                self.btn_conn.config(text="Déconnecter")
                self.combo_port.config(state="disabled")
                self.combo_baud.config(state="disabled")
                self.btn_refresh.config(state="disabled")
                self.log_frame.config(text=f"Trames reçues ({port} - {baud} bauds)")
                self.append_log(f"[INFO] Connecté à {port} ({baud} bauds)")
                threading.Thread(target=self.read_loop, daemon=True).start()
            except Exception as e:
                self.append_log(f"[ERREUR] Impossible d'ouvrir {port} : {e}")
        else:
            self.disconnect()

    def disconnect(self):
        was_running = self.running
        self.running = False
        if self.ser and self.ser.is_open:
            self.ser.close()
        self.btn_conn.config(text="Connecter")
        self.combo_port.config(state="normal")
        self.combo_baud.config(state="normal")
        self.btn_refresh.config(state="normal")
        self.log_frame.config(text="Trames reçues (déconnecté)")
        if was_running:
            self.append_log("[INFO] Déconnecté.")

    def read_loop(self):
        while self.running:
            try:
                raw = self.ser.readline()
                if raw:
                    line = raw.decode("utf-8", errors="replace").strip()
                    self.root.after(0, self.handle_line, line)
            except Exception as e:
                if self.running:
                    self.root.after(0, self.append_log, f"[ERREUR] {e}")
                    self.root.after(0, self.disconnect)
                break

    def handle_line(self, line):
        self.append_log(line)
        m = REGEX_TRAME.search(line)
        if m:
            led = int(m.group(1))
            counter = int(m.group(2))
            self.lbl_counter.config(text=f"Compteur : {counter}")
            self.lbl_led.config(text=f"LEDs : {led} (0x{led:04X} | {led:016b})")
            self.lbl_bytes.config(
                text=f"Trame 4 octets : 0x{led>>8:02X} 0x{led&0xFF:02X} 0x{counter>>8:02X} 0x{counter&0xFF:02X}"
            )
            for idx in range(16):
                bit = 15 - idx
                color = "#22c55e" if (led & (1 << bit)) else "#444"
                self.canvas.itemconfig(self.led_circles[idx], fill=color)

    def append_log(self, text):
        self.log.config(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def on_close(self):
        self.disconnect()
        self.root.destroy()

if __name__ == "__main__":
    root = tk.Tk()
    SerialMonitorApp(root)
    root.mainloop()