import queue
import threading
import time
import tkinter as tk
from tkinter import ttk, scrolledtext
import serial
import serial.tools.list_ports

SYNC_1 = 0xAA
SYNC_2 = 0x55
FRAME_LEN = 22
MAX_LOG_LINES = 1000


class FrameMonitorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Moniteur Trames UART - RF CONNECT (22 octets)")
        self.root.geometry("820x520")

        self.ser = None
        self.running = False
        self.frame_num = 0
        self.msg_queue = queue.Queue()

        # --- Barre de connexion ---
        top = ttk.Frame(root, padding=10)
        top.pack(fill="x")

        ttk.Label(top, text="Port COM :").pack(side="left")
        self.port_var = tk.StringVar()
        self.combo_port = ttk.Combobox(top, textvariable=self.port_var, width=22)
        self.combo_port.pack(side="left", padx=4)
        self.refresh_ports()

        ttk.Label(top, text="Baud rate :").pack(side="left", padx=(6, 0))
        self.baud_var = tk.StringVar(value="115200")
        self.combo_baud = ttk.Combobox(
            top,
            textvariable=self.baud_var,
            values=["9600", "19200", "38400", "57600", "115200", "230400"],
            width=9,
        )
        self.combo_baud.pack(side="left", padx=4)

        ttk.Label(top, text="Mode :").pack(side="left", padx=(6, 0))
        self.mode_var = tk.StringVar(value="SYNC AA 55 (22o)")
        self.combo_mode = ttk.Combobox(
            top,
            textvariable=self.mode_var,
            values=["SYNC AA 55 (22o)", "Libre (silence)", "Texte (ligne)"],
            width=17,
            state="readonly",
        )
        self.combo_mode.pack(side="left", padx=4)

        self.btn_refresh = ttk.Button(top, text="Rafraîchir", command=self.refresh_ports)
        self.btn_refresh.pack(side="left", padx=3)

        self.btn_conn = ttk.Button(top, text="Connecter", command=self.toggle_connection)
        self.btn_conn.pack(side="left", padx=3)

        ttk.Button(top, text="Effacer", command=self.clear_log).pack(side="left", padx=3)

        # --- Résumé en direct ---
        info = ttk.LabelFrame(root, text="Dernière trame reçue", padding=10)
        info.pack(fill="x", padx=10, pady=4)

        row1 = ttk.Frame(info)
        row1.pack(fill="x")
        self.lbl_num = ttk.Label(row1, text="N° trame : 0", font=("Segoe UI", 13, "bold"))
        self.lbl_num.pack(side="left", padx=(0, 25))
        self.lbl_size = ttk.Label(row1, text="Nombre d'octets : --", font=("Segoe UI", 13, "bold"))
        self.lbl_size.pack(side="left")

        self.lbl_frame = ttk.Label(info, text="Trame : --", font=("Consolas", 11))
        self.lbl_frame.pack(anchor="w", pady=(6, 0))

        # --- Journal des trames ---
        self.log_frame = ttk.LabelFrame(root, text="Trames reçues (déconnecté)", padding=8)
        self.log_frame.pack(fill="both", expand=True, padx=10, pady=8)

        self.log = scrolledtext.ScrolledText(
            self.log_frame, height=16, font=("Consolas", 10), state="disabled"
        )
        self.log.pack(fill="both", expand=True)

        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(30, self.poll_queue)

    def refresh_ports(self):
        current = self.port_var.get().strip()
        ports = [f"{p.device} - {p.description}" for p in serial.tools.list_ports.comports()]
        self.combo_port["values"] = ports
        if current and current in ports:
            self.port_var.set(current)
        elif ports:
            self.port_var.set(ports[0])
        else:
            self.port_var.set("")

    def clear_log(self):
        self.frame_num = 0
        self.lbl_num.config(text="N° trame : 0")
        self.lbl_size.config(text="Nombre d'octets : --")
        self.lbl_frame.config(text="Trame : --")
        self.log.config(state="normal")
        self.log.delete("1.0", "end")
        self.log.config(state="disabled")

    def toggle_connection(self):
        if not self.running:
            raw_port = self.port_var.get().strip()
            port = raw_port.split(" - ", 1)[0].strip()
            if not port:
                self.append_lines(["[ERREUR] Aucun port COM sélectionné (branchez la Basys 3 puis cliquez sur Rafraîchir)."])
                return
            try:
                baud = int(self.baud_var.get().strip())
                if baud <= 0:
                    raise ValueError
            except ValueError:
                self.append_lines(["[ERREUR] Baud rate invalide (ex: 115200)."])
                return

            mode = self.mode_var.get()
            try:
                self.ser = serial.Serial(port, baudrate=baud, timeout=0.2)
                self.ser.reset_input_buffer()
                self.running = True
                self.btn_conn.config(text="Déconnecter")
                self.combo_port.config(state="disabled")
                self.combo_baud.config(state="disabled")
                self.combo_mode.config(state="disabled")
                self.btn_refresh.config(state="disabled")
                self.log_frame.config(text=f"Trames reçues ({port} - {baud} bauds - {mode})")
                self.append_lines([f"[INFO] Connecté à {port} ({baud} bauds, mode {mode})"])
                threading.Thread(target=self.read_loop, args=(mode,), daemon=True).start()
            except Exception as e:
                self.append_lines([f"[ERREUR] Impossible d'ouvrir {port} : {e}"])
        else:
            self.disconnect()

    def disconnect(self):
        was_running = self.running
        self.running = False
        if self.ser and self.ser.is_open:
            try:
                self.ser.close()
            except Exception:
                pass
        self.btn_conn.config(text="Connecter")
        self.combo_port.config(state="normal")
        self.combo_baud.config(state="normal")
        self.combo_mode.config(state="readonly")
        self.btn_refresh.config(state="normal")
        self.log_frame.config(text="Trames reçues (déconnecté)")
        if was_running:
            self.append_lines(["[INFO] Déconnecté."])

    def _read_sync_frame(self):
        """Recalage sur SYNC (0xAA 0x55) puis lecture des 20 octets suivants."""
        while self.running:
            b = self.ser.read(1)
            if not b:
                return b""
            if b[0] == SYNC_1:
                while self.running:
                    b2 = self.ser.read(1)
                    if not b2:
                        return b""
                    if b2[0] == SYNC_2:
                        reste = self.ser.read(FRAME_LEN - 2)
                        return bytes([SYNC_1, SYNC_2]) + reste
                    if b2[0] != SYNC_1:
                        break
        return b""

    def _read_silence_frame(self, silence_s=0.02):
        """Lit tous les octets d'une rafale jusqu'à un silence de silence_s secondes."""
        premier = self.ser.read(1)
        if not premier:
            return b""
        buf = bytearray(premier)
        last_rx = time.monotonic()
        while self.running:
            waiting = self.ser.in_waiting
            if waiting > 0:
                buf.extend(self.ser.read(waiting))
                last_rx = time.monotonic()
            else:
                if time.monotonic() - last_rx >= silence_s:
                    break
                time.sleep(0.001)
        return bytes(buf)

    def read_loop(self, mode):
        while self.running:
            try:
                if mode == "SYNC AA 55 (22o)":
                    raw = self._read_sync_frame()
                elif mode == "Libre (silence)":
                    raw = self._read_silence_frame()
                else:
                    raw = self.ser.readline()

                if raw:
                    self.msg_queue.put(("frame", raw, mode))
            except Exception as e:
                if self.running:
                    self.msg_queue.put(("error", str(e), mode))
                break

    def poll_queue(self):
        lines = []
        last_frame = None
        should_disconnect = False

        while not self.msg_queue.empty():
            kind, payload, mode = self.msg_queue.get_nowait()
            if kind == "frame":
                self.frame_num += 1
                nb = len(payload)
                if mode == "Texte (ligne)":
                    contenu = payload.decode("utf-8", errors="replace").strip()
                else:
                    contenu = payload.hex(" ").upper()
                lines.append(f"Trame #{self.frame_num:<6} | {nb:2d} octets | {contenu}")
                last_frame = (self.frame_num, nb, contenu)
            elif kind == "error":
                lines.append(f"[ERREUR] {payload}")
                should_disconnect = True

        if last_frame is not None:
            num, nb, contenu = last_frame
            self.lbl_num.config(text=f"N° trame : {num}")
            self.lbl_size.config(text=f"Nombre d'octets : {nb}")
            self.lbl_frame.config(text=f"Trame : {contenu}")

        if lines:
            self.append_lines(lines)

        if should_disconnect:
            self.disconnect()

        self.root.after(30, self.poll_queue)

    def append_lines(self, lines):
        self.log.config(state="normal")
        self.log.insert("end", "\n".join(lines) + "\n")
        total_lines = int(self.log.index("end-1c").split(".")[0])
        if total_lines > MAX_LOG_LINES:
            self.log.delete("1.0", f"{total_lines - MAX_LOG_LINES}.0")
        self.log.see("end")
        self.log.config(state="disabled")

    def on_close(self):
        self.disconnect()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    FrameMonitorApp(root)
    root.mainloop()
