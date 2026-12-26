import os
import json
import shutil

def main():
    target_dir = "/output"
    target_file = os.path.join(target_dir, "PREDICTED.json")
    
    # 确保目录存在
    if not os.path.exists(target_dir):
        os.makedirs(target_dir, exist_ok=True)
    
    # 复制或创建 PREDICTED.json
    if os.path.exists("PREDICTED.json"):
        shutil.copy("PREDICTED.json", target_file)
    else:
        with open(target_file, "w") as f:
            json.dump({
                "handle": "pending",
                "order": {},
                "receipt": {}
            }, f)
    
    print("Initialization complete. PREDICTED.json is ready in /output.")

if __name__ == "__main__":
    main()
