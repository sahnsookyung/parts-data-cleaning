import sys

# Conditional imports for the Google GenAI SDK
try:
    from google import genai
    from google.genai.errors import APIError as GenAI_APIError
    # No need for BatchOperation import since we use duck typing/attributes directly
except ImportError:
    genai = None
    GenAI_APIError = Exception
    print("Error: 'google-genai' library is required. Please install it with 'pip install google-genai'")
    sys.exit(1)

# ANSI color codes for terminal output
PURPLE = '\033[95m'
GREEN = '\033[92m'
RED = '\033[91m'
CYAN = '\033[96m'
RESET_COLOR = '\033[0m'


def list_all_batch_operations(client: genai.Client):
    """Lists all batch operations (jobs) submitted by the user."""
    print(f"{PURPLE}--- Listing All Batch Jobs (Operations) ---{RESET_COLOR}")

    operations_found = False
    try:
        # FIX 1: Use client.batches.list() to correctly retrieve batch jobs.
        # Batch jobs return a BatchOperation object, which uses direct attributes.
        for op in client.batches.list():
            operations_found = True

            # The state is accessed directly via op.state.name on the BatchOperation object.
            state = op.state.name

            # Check for error status (op.error will be set if the job failed)
            error_info = f" (Error: {op.error.message})" if op.error else ""

            print(f"[{op.name}]")
            print(f"  Status: {CYAN}{state}{RESET_COLOR}{error_info}")
            # The output URI is a direct attribute, not nested under metadata.
            print(f"  Output URI: {op.output_file_uri}")
            # Creation time is a direct attribute.
            print(f"  Creation Time: {op.create_time}")
            print("-" * 40)

        if not operations_found:
            print(f"{GREEN}No batch jobs found.{RESET_COLOR}")

    except GenAI_APIError as e:
        print(f"{RED}API Error while listing operations: {e}{RESET_COLOR}")
    except Exception as e:
        # This catches the original 'Models' error.
        print(f"{RED}An unexpected error occurred: {e}{RESET_COLOR}")


def get_job_status(client: genai.Client, job_name: str):
    """Retrieves the status and details of a specific batch job."""
    print(f"\n{PURPLE}--- Getting Status for Job: {job_name} ---{RESET_COLOR}")
    try:
        # FIX: Pass the job_name using the keyword argument 'name'.
        # The 'self' (client.batches) is the first argument, and 'name' is the second.
        # Calling it as a positional argument causes the "2 were given" error.
        job = client.batches.get(name=job_name)

        # Access attributes directly on the BatchOperation object (job.state.name).
        state = job.state.name

        error_info = f" (Error: {job.error.message})" if job.error else ""

        print(f"  Current Status: {CYAN}{state}{RESET_COLOR}{error_info}")
        if job.state.name in ["COMPLETED", "FAILED"]:
            # Output URI is accessed directly (job.output_file_uri).
            print(f"  Job is complete. Output URI: {job.output_file_uri}")
        else:
            print("  Job is still running or pending...")

    except GenAI_APIError as e:
        print(f"{RED}Error retrieving job status for {job_name}: {e}{RESET_COLOR}")
    except Exception as e:
        # This catches the original 'str' object error.
        print(f"{RED}An unexpected error occurred: {e}{RESET_COLOR}")


def delete_job(client: genai.Client, job_name: str):
    """Deletes a batch job operation."""
    print(f"\n{PURPLE}--- Deleting Job: {job_name} ---{RESET_COLOR}")
    try:
        # FIX 3: Use client.batches.delete(job_name) to delete the job.
        client.batches.delete(job_name)
        print(f"{GREEN}Successfully requested deletion of job: {job_name}{RESET_COLOR}")
        print("Note: The deletion operation may take a moment to be reflected in the list.")
    except GenAI_APIError as e:
        print(f"{RED}Error deleting job {job_name}: {e}{RESET_COLOR}")
    except Exception as e:
        print(f"{RED}An unexpected error occurred: {e}{RESET_COLOR}")


def main():
    """Main function to initialize the client and run the management tools."""
    try:
        client = genai.Client()
    except Exception as e:
        print(
            f"{RED}Failed to initialize Gemini Client. Ensure you are authenticated and have the 'google-genai' library installed: {e}{RESET_COLOR}")
        sys.exit(1)

    # 1. List all current jobs
    list_all_batch_operations(client)

    # 2. Example of checking a specific job
    # NOTE: Replace this placeholder with an actual job name from the list above (e.g., 'batchOperations/...')
    EXAMPLE_JOB_NAME = "batchOperations/placeholder-job-name-12345"
    get_job_status(client, EXAMPLE_JOB_NAME)

    # 3. Example of deleting a specific job
    # NOTE: Uncomment the line below and replace the placeholder to delete a job.
    # WARNING: Only delete jobs you no longer need.
    # delete_job(client, EXAMPLE_JOB_NAME)


if __name__ == "__main__":
    main()
