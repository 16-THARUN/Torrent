import customtkinter as ctk # Modern UI Engine
from tkinter import filedialog, messagebox
import sys, asyncio, threading, os, subprocess, time
from PIL import Image, ImageTk
import pystray
from pystray import MenuItem as item

# --- INTEGRATED ENGINE MODULES ---
# Ensure these .py files are in: C:\Users\HP\Ttorrent$
from parser import parse_torrent_file
from dht import get_peers_from_dht
from tracker_peers import get_peers_from_tracker
from connect_to_peer_async import AsyncPeerDownloader

# 1. FIXED DEPLOYMENT HELPER (Now correctly joins paths)
def get_resource_path(relative_path):
    """ Get absolute path to resource, works for dev and for PyInstaller """
    try:
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)

class BitTorrentApp:
    def __init__(self, root):
        self.root = root
        self.root.title("!ttorrent")
        self.root.geometry("620x680")
        
        # 2. Native Theming
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        
        # 3. Attributes & Config
        self.current_torrent_path = None
        self.last_downloaded = 0
        self.download_type = ctk.StringVar(value="Movie") 
        self.download_folder = r"D:\TorrentDownloads"
        self.downloader = None 
        
        # 4. Icon & Title Bar Persistence
        try: 
            # Fix: Calling helper with filename
            self.icon_path = get_resource_path("ip3.png") 
            self.icon_raw = Image.open(self.icon_path).convert("RGBA")
            self.icon_photo = ImageTk.PhotoImage(self.icon_raw.resize((32, 32)))
            
            # Sets icon in Title Bar & Taskbar
            self.root.iconphoto(True, self.icon_photo)
            
            # Header Logo
            self.header_logo = ctk.CTkImage(light_image=self.icon_raw,
                                            dark_image=self.icon_raw,
                                            size=(48, 48))
        except Exception as e:
            print(f"📡 Icon Load Error: {e}")

        self.root.protocol('WM_DELETE_WINDOW', self.minimize_to_tray)
        self.setup_ui()

    def setup_ui(self):
        # --- HEADER SECTION ---
        header_frame = ctk.CTkFrame(self.root, fg_color="transparent")
        header_frame.pack(pady=15)

        if hasattr(self, 'header_logo'):
            ctk.CTkLabel(header_frame, image=self.header_logo, text="").pack(side="left", padx=10)

        ctk.CTkLabel(header_frame, text="!ttorrent", 
                     font=("Consolas", 26, "bold"), text_color="#00FFC8").pack(side="left")

        # --- TARGET ACQUISITION (Rounded Input) ---
        input_frame = ctk.CTkFrame(self.root, corner_radius=15)
        input_frame.pack(pady=10, padx=20, fill="x")
        
        ctk.CTkLabel(input_frame, text=" TARGET ACQUISITION:", font=("Consolas", 15)).pack(anchor="w", padx=15, pady=(5,0))

        self.magnet_var = ctk.StringVar()
        self.magnet_entry = ctk.CTkEntry(input_frame, textvariable=self.magnet_var,
                                         placeholder_text="Enter Magnet Link...",
                                         height=35, font=("Consolas", 11))
        self.magnet_entry.pack(side="left", fill="x", expand=True, padx=10, pady=10)

        ctk.CTkButton(input_frame, text="ADD LINK", fg_color="#2E7D32", hover_color="#1B5E20", 
                      width=90, command=self.handle_manual_add).pack(side="left", padx=5)
        
        ctk.CTkButton(input_frame, text="OPEN FILE", fg_color="#1565C0", hover_color="#0D47A1", 
                      width=90, command=self.open_torrent_file).pack(side="left", padx=5)

        # --- MODE SELECTION ---
        mode_frame = ctk.CTkFrame(self.root, fg_color="transparent")
        mode_frame.pack(pady=5)
        
        ctk.CTkRadioButton(mode_frame, text="Movie Mode", variable=self.download_type, value="Movie").pack(side="left", padx=10)
        ctk.CTkRadioButton(mode_frame, text="Game Mode", variable=self.download_type, value="Game").pack(side="left", padx=10)

        # --- STATUS & PROGRESS ---
        self.status_label = ctk.CTkLabel(self.root, text="Waiting for coordinates...", 
                                         font=("Consolas", 12), text_color="#888888")
        self.status_label.pack(pady=10)

        self.progress = ctk.CTkProgressBar(self.root, width=500, height=15, progress_color="#00FFC8")
        self.progress.pack(pady=5)
        self.progress.set(0) # 0.0 to 1.0
        
        self.stats_label = ctk.CTkLabel(self.root, text="0% | 0 KB/s", font=("Consolas", 11))
        self.stats_label.pack()

        # --- MISSION LOG (High Contrast) ---
        ctk.CTkLabel(self.root, text="LIVE MISSION LOG:", font=("Consolas", 20), text_color="#00FFC8").pack(anchor="w", padx=25)
        self.log_box = ctk.CTkTextbox(self.root, height=150, font=("Consolas", 11), 
                                      fg_color="#0A0A0A", text_color="#00FF41")
        self.log_box.pack(padx=20, pady=5, fill="both", expand=True)

        # --- STEALTH SWITCH ---
        self.theme_switch = ctk.CTkSwitch(self.root, text="Dark Mode", command=self.toggle_theme)
        self.theme_switch.select() 
        self.theme_switch.place(x=510, y=10)

    # --- LOGIC METHODS (Theme, Sync, Engine) ---
    def toggle_theme(self):
        if self.theme_switch.get() == 1:
            ctk.set_appearance_mode("dark")
            self.theme_switch.configure(text="Dark Mode") 
        else:
            ctk.set_appearance_mode("light")
            self.theme_switch.configure(text="Light Mode") 

    def update_ui_loop(self):
        if self.downloader and hasattr(self.downloader, 'pm') and self.downloader.pm:
            pm = self.downloader.pm
            perc = (len(pm.completed) / pm.num_pieces) * 100 if pm.num_pieces > 0 else 0
            cur_bytes = self.downloader.downloaded
            speed = (cur_bytes - self.last_downloaded) / 1024 
            self.last_downloaded = cur_bytes
            speed_str = f"{speed/1024:.2f} MB/s" if speed > 1024 else f"{speed:.1f} KB/s"
            
            self.progress.set(perc / 100)
            self.stats_label.configure(text=f"{perc:.1f}% | {speed_str}")
            if self.download_type.get() == "Movie" and perc >= 94.0:
                self.status_label.configure(text="✨ MISSION READY (94%) - EXTRACTING", text_color="#00FFC8")
        self.root.after(1000, self.update_ui_loop)

    def open_torrent_file(self):
        path = filedialog.askopenfilename(filetypes=[("Torrent", "*.torrent"), ("All", "*.*")])
        if path:
            self.current_torrent_path = path
            self.status_label.configure(text=f"✅ Loaded: {os.path.basename(path)}")
            threading.Thread(target=self.run_engine_thread, args=(path,), daemon=True).start()
            self.update_ui_loop()

    def run_engine_thread(self, path):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            meta = parse_torrent_file(path)
            out = os.path.join(self.download_folder, meta.get('name', 'Bond_007.mp4'))
            all_peers = list(set(get_peers_from_tracker(path, ["udp://tracker.opentrackr.org:1337/announce"]) + get_peers_from_dht(meta['info_hash'])))
            self.downloader = AsyncPeerDownloader(path, all_peers, out, max_peers=400)
            loop.run_until_complete(self.downloader.download())
            if self.download_type.get() == "Movie": self.finalize_movie(out)
        except Exception as e: print(f"Engine Error: {e}")

    def finalize_movie(self, path):
        fixed = path.replace(".mp4", "_Fixed.mp4")
        subprocess.run(['ffmpeg', '-y', '-i', path, '-c', 'copy', '-map', '0', fixed], capture_output=True)

    def handle_manual_add(self):
        if self.magnet_var.get().startswith("magnet:"): self.status_label.configure(text="Querying DHT/Trackers...")
        else: messagebox.showerror("Error", "Invalid Magnet")

    def minimize_to_tray(self):
        self.root.withdraw()
        try: image = Image.open(self.icon_path)
        except: image = Image.new('RGB', (64, 64), color='blue')
        menu = (item('Show !ttorrent', lambda: (self.tray_icon.stop(), self.root.deiconify())), item('Exit', os._exit))
        self.tray_icon = pystray.Icon("!ttorrent", image, "!ttorrent", menu)
        threading.Thread(target=self.tray_icon.run, daemon=True).start()

if __name__ == "__main__":
    app_root = ctk.CTk()
    app = BitTorrentApp(app_root)
    app_root.mainloop()