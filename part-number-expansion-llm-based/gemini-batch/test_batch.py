import json
import os
import time

from google import genai
from google.genai import types

# --- Configuration ---
# IMPORTANT: Ensure GEMINI_API_KEY is set in your environment variables.
# os.environ['GEMINI_API_KEY'] = "YOUR_API_KEY"

# The local filename we will create and upload
INPUT_FILE_NAME = "test_batch_requests.jsonl"
MODEL_NAME = "gemini-2.5-flash"  # Recommended model for fast batch processing
# Replace with the actual cached content ID for your system prompt
CACHED_CONTENT_ID = "cachedContents/it9tkqfrna8samntxiy2gzzbg66cdocdr6pv3515"


# --- Main Execution Function ---

def create_and_run_batch_job():
    """
    Creates the local file, uploads it via SDK, starts the batch job, monitors it,
    and cleans up all resources.
    """
    client = None
    uploaded_file = None
    batch_job = None

    # 1. Create a sample JSONL file locally
    print(f"1. Creating local test file: {INPUT_FILE_NAME}")
    try:
        requests = [
            {"key": "input-0", "request": {"contents": [{"role": "user", "parts": [{
                "text": "Additional part number(s): \"24410-3C100 / SK=24410-25000/2B000 [SS-25001 Y]/3C100[SS-3C300 M]/3C200/3C250 / 24410-2G100<SS-2G101>(SS-2G810)\u2260\"\n"}]}],
                                           "generation_config": {"temperature": 0.2},
                                           "cached_content": CACHED_CONTENT_ID}},
            {"key": "input-1", "request": {"contents": [{"role": "user", "parts": [{
                "text": "Additional part number(s): \"24420-03000\u226024420-03001[SS-03010 by HD]\u226024420-03100\"\n"}]}],
                                           "generation_config": {"temperature": 0.2},
                                           "cached_content": CACHED_CONTENT_ID}}
        ]
        with open(INPUT_FILE_NAME, "w") as f:
            for req in requests:
                f.write(json.dumps(req) + "\n")
        print("   Local file created successfully.")
    except Exception as e:
        print(f"❌ Error creating local file: {e}")
        return

    # 2. Initialize Client
    try:
        client = genai.Client()
    except Exception as e:
        print(f"❌ Error initializing Gemini client: {e}")
        return

    # 3. Upload the file using the SDK
    print(f"\n2. Attempting to upload file using `client.files.upload()`...")
    try:
        # Use 'rb' (read binary) mode, which is required for the SDK file handle
        with open(INPUT_FILE_NAME, 'rb') as file_handle:
            uploaded_file = client.files.upload(
                file=file_handle,
                config=types.UploadFileConfig(
                    display_name=INPUT_FILE_NAME,
                    # We use the correct MIME type for JSONL batch inputs
                    mime_type='application/jsonl'
                )
            )

        print("✅ **UPLOAD SUCCESSFUL!**")
        print(f"   Uploaded File Name (Resource ID): {uploaded_file.name}")

    except Exception as e:
        print("❌ **UPLOAD FAILED!**")
        print(f"   An error occurred during SDK upload: {type(e).__name__}: {e}")
        # Proceed to local cleanup
        cleanup_local()
        return

    # --- New Logic: Create and Monitor Batch Job ---

    # 4. Create the Batch Job
    print("\n3. Creating Batch Job...")
    try:
        batch_job = client.batches.create(
            # The uploaded file resource ID is passed here
            input_file=uploaded_file.name,
            model=MODEL_NAME
        )
        print(f"   Batch Job created successfully. Name: {batch_job.name}")
        print("   Monitoring job status...")

        # 5. Monitor the Job Status
        while batch_job.state not in [types.BatchJob.State.COMPLETED, types.BatchJob.State.FAILED]:
            print(f"   Current status: {batch_job.state.name}. Waiting 10 seconds...")
            time.sleep(10)
            batch_job = client.batches.get(name=batch_job.name)

        if batch_job.state == types.BatchJob.State.COMPLETED:
            print("\n✅ **BATCH JOB COMPLETED!**")
            print(f"   Results available in output file: {batch_job.output_file}")
            # You would typically download the results file here using client.files.get()
        else:
            print(f"\n❌ **BATCH JOB FAILED!** Final state: {batch_job.state.name}")
            print(f"   Error details: {batch_job.error}")

    except Exception as e:
        print(f"❌ An error occurred during batch job creation/monitoring: {e}")

    # --- Cleanup ---
    print("\n4. Starting Cleanup...")

    # Delete the output file if it exists
    if batch_job and batch_job.output_file:
        try:
            client.files.delete(name=batch_job.output_file)
            print(f"   Output file {batch_job.output_file} deleted.")
        except Exception as e:
            print(f"Warning: Could not delete output file: {e}")

    # Delete the input file resource
    if uploaded_file:
        try:
            client.files.delete(name=uploaded_file.name)
            print(f"   Input file {uploaded_file.name} deleted.")
        except Exception as e:
            print(f"Warning: Could not delete uploaded file resource: {e}")

    # Delete the local file
    cleanup_local()

    print("Cleanup complete.")


def cleanup_local():
    """Deletes the local JSONL file."""
    if os.path.exists(INPUT_FILE_NAME):
        os.remove(INPUT_FILE_NAME)
        print(f"   Local file {INPUT_FILE_NAME} deleted.")


if __name__ == "__main__":
    create_and_run_batch_job()