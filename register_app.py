import winreg
import sys
import os

def register_magnet_link():
    # 1. Get paths
    python_exe = sys.executable
    # Path to your main GUI file
    script_path = os.path.abspath("tt_gui.py") 
    
    # This is the command Windows runs when you click a link
    # The "%1" is the actual magnet link text being passed in
    command = f'"{python_exe}" "{script_path}" "%1"'

    try:
        # Create Key: HKEY_CLASSES_ROOT\magnet
        key = winreg.CreateKey(winreg.HKEY_CLASSES_ROOT, "magnet")
        winreg.SetValue(key, "", winreg.REG_SZ, "URL:Magnet Protocol")
        winreg.SetValueEx(key, "URL Protocol", 0, winreg.REG_SZ, "")
        
        # Create Key: magnet\shell\open\command
        cmd_key = winreg.CreateKey(key, r"shell\open\command")
        winreg.SetValue(cmd_key, "", winreg.REG_SZ, command)
        
        print("✅ Magnet Protocol Registered Successfully!")
    except PermissionError:
        print("❌ Error: You must run this script as ADMINISTRATOR.")

if __name__ == "__main__":
    register_magnet_link()