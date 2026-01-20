import os
import sys
from typing import List, Any

# Conditional imports
try:
    from google import genai
    from google.genai.errors import APIError as GenAI_APIError
except ImportError:
    genai = None
    GenAI_APIError = Exception

# ANSI color codes for terminal output
RED = '\033[91m'
GREEN = '\033[92m'
BLUE = '\033[94m'
CYAN = '\033[96m'
RESET_COLOR = '\033[0m'

# The same temporary directory used in batch_processor.py
TEMP_DIR = os.path.join(os.getcwd(), "batch_requests_inputs")
LAST_JOB_FILE = os.path.join(TEMP_DIR, "last_batch_job.txt")


class CleanupUtility:
    """Utility for manually cleaning up persistent files on the Gemini API."""

    def __init__(self):
        if genai is None:
            raise ImportError(f"{RED}The 'google-genai' library is required for CleanupUtility.{RESET_COLOR}")
        self.client = genai.Client()

    def _delete_file(self, file_name: str) -> bool:
        """Deletes a single file given its full API name (e.g., 'files/file-xxxxxxxx')."""
        try:
            # The API uses 'files/' prefix, but the name passed here might already have it
            name_to_delete = file_name
            if not name_to_delete.startswith("files/"):
                # Handle cases where the name might be just the 'file-xxx' part (e.g., from job.output_file_uri)
                name_to_delete = f"files/{file_name}"

            self.client.files.delete(name=name_to_delete)
            print(f"  {self.GREEN}Successfully deleted API file: {name_to_delete}{self.RESET_COLOR}")
            return True
        except GenAI_APIError as e:
            # Ignore "not found" errors, as the input file might have been deleted if the job failed quickly
            if "NOT_FOUND" in str(e).upper():
                print(f"  {self.CYAN}Warning: File {file_name} not found on API (already deleted?).{RESET_COLOR}")
                return True
            print(f"  {self.RED}Error deleting file {file_name}: {e}{self.RESET_COLOR}")
            return False
        except Exception as e:
            print(f"  {self.RED}An unexpected error occurred during file deletion: {e}{self.RESET_COLOR}")
            return False

    def list_files(self) -> List[Any]:
        """Lists all files uploaded to the Gemini API."""
        print(f"\n{self.BLUE}--- Listing All Persistent API Files ---{RESET_COLOR}")
        files = []
        try:
            for f in self.client.files.list(config={"page_size": 50}):
                files.append(f)
                print(
                    f"  {f.name} (Display: {getattr(f, 'display_name', 'N/A')}, Size: {f.size_bytes} bytes, Created: {f.create_time})")

            print(f"\nFound {len(files)} persistent file(s) on the API. **Remember to delete them.**")
        except Exception as e:
            print(f"{self.RED}Error listing files: {e}{self.RESET_COLOR}")
        return files

    def delete_last_batch_files(self):
        """Reads the last job name and attempts to delete the associated API files."""
        if not os.path.exists(LAST_JOB_FILE):
            print(f"{RED}Error: Could not find the last job name file at {LAST_JOB_FILE}{RESET_COLOR}")
            print("Please run the batch processor first, or use --list to see all files.")
            return

        with open(LAST_JOB_FILE, 'r') as f:
            job_name = f.read().strip()

        if not job_name or job_name == "batches/DRY-RUN-INSPECTION-ONLY":
            print(f"{CYAN}Last job name was for a DRY RUN or empty. No API files to delete.{RESET_COLOR}")
            return

        print(f"\n{self.BLUE}--- Deleting Files for Last Job: {job_name} ---{RESET_COLOR}")

        try:
            # 1. Get job details
            job = self.client.batches.get(name=job_name)

            # The input file is stored in 'src'
            input_file_name = getattr(job, 'src', None)

            # The output file URI contains the API file name
            output_uri = job.output_file_uri
            output_file_name = output_uri.split('/')[-1] if output_uri else None

            # 2. Delete Input File
            if input_file_name:
                print(f"Attempting to delete Input File (Source): {input_file_name}")
                self._delete_file(input_file_name)

            # 3. Delete Output File
            if output_file_name:
                print(f"Attempting to delete Output File: {output_file_name}")
                self._delete_file(output_file_name)

            # Optional: Delete the job name file to prevent re-running cleanup on the same job
            os.remove(LAST_JOB_FILE)
            print(f"{GREEN}Cleanup complete. Last job file deleted locally.{RESET_COLOR}")

        except GenAI_APIError as e:
            print(f"{RED}Error retrieving job details for cleanup: {e}{RESET_COLOR}")
            print(
                f"{CYAN}Hint: The job might have expired. Try running 'python {sys.argv[0]} --list' and manually clean up.{RESET_COLOR}")
        except Exception as e:
            print(f"{RED}An unexpected error occurred during batch file cleanup: {e}{RESET_COLOR}")


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Utility for cleaning up persistent Gemini API files.")
    parser.add_argument("--delete-last", action="store_true",
                        help=f"Delete files associated with the job name saved in '{LAST_JOB_FILE}'.")
    parser.add_argument("--list", action="store_true", help="List all files currently stored on the API.")
    parser.add_argument("--delete", type=str,
                        help="Delete a specific file by its full name (e.g., files/file-xxxxxxxx).")

    if len(sys.argv) == 1:
        parser.print_help(sys.stderr)
        print(f"\n{CYAN}Note: To clean up the last run, use '--delete-last'.{RESET_COLOR}")
        sys.exit(1)

    args = parser.parse_args()
    cleanup = CleanupUtility()

    if args.list:
        cleanup.list_files()

    if args.delete:
        cleanup._delete_file(args.delete)

    if args.delete_last:
        cleanup.delete_last_batch_files()


if __name__ == "__main__":
    main()