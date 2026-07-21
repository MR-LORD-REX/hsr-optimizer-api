from huggingface_hub import HfApi
import os
import sys

if __name__ == "__main__":
    HF_TOKEN = os.environ.get("HF_TOKEN")
    
    SPACE_ID = os.environ.get("HF_SPACE_ID", "ILCapitano01/gi-card-api")
    
    if not HF_TOKEN:
        print("Error: HF_TOKEN environment variable is not set. Please add it to GitHub Secrets.")
        sys.exit(1)
        
    api = HfApi(token=HF_TOKEN)
    print(f"Restarting Hugging Face Space: {SPACE_ID}...")
    try:
        api.restart_space(repo_id=SPACE_ID,factory_reboot=True)
        print("Successfully requested space restart.")
    except Exception as e:
        print(f"Failed to restart space: {e}")
        sys.exit(1)
