import asyncio
import os
import sys

# Add the current directory to sys.path just in case 
# this helps Pylance/Python find it
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

try:
    # This matches: from filename import function_name
    from download import main as run_download_logic
except ImportError:
    print("❌ Error: download.py not found in this folder!")
    sys.exit(1)

async def run_game_mission():
    # Replace with your actual PC Game Info Hash
    game_info_hash = b'YOUR_GAME_INFO_HASH_HERE' 
    print(f"🎮 Initializing Game Download...")
    await run_download_logic()

if __name__ == "__main__":
    # Windows-specific socket policy
    if os.name == 'nt':
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    try:
        asyncio.run(run_game_mission())
    except KeyboardInterrupt:
        print("\n🛑 Game download paused. Progress saved.")
    finally:
        # For games, we don't use FFmpeg. We just confirm data on disk.
        print("💾 All downloaded blocks have been flushed to disk.")