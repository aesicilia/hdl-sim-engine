import os
import time
import shutil
import asyncio
from config import OUTPUT_DIR

async def cleanup_old_simulations(sim_dir=OUTPUT_DIR, max_age_seconds=86400):
    """
    It runs in a loop in the background.
    It searches for folders in "OUTPUT_DIR" that exceed 'max_age_seconds' (24 hours by default) and deletes them.
    """
    while True:
        if os.path.exists(sim_dir):
            now = time.time()
            
            for folder in os.listdir(sim_dir):
                folder_path = os.path.join(sim_dir, folder)
                
                #Make sure it's a folder (the UUIDs)
                if os.path.isdir(folder_path):
                    folder_mtime = os.path.getmtime(folder_path)
                    
                    # If the folder's age exceeds the maximum, it is deleted.
                    if (now - folder_mtime) > max_age_seconds:
                        try:
                            shutil.rmtree(folder_path)
                            print(f"[CLEANUP] Old simulation removed: {folder}")
                        except Exception as e:
                            print(f"[CLEANUP] Error deleting {folder}: {e}")
                            
        # Wait 1 hour (3600 seconds) before sweeping again
        await asyncio.sleep(3600)