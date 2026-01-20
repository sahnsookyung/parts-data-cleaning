import sys
from datetime import datetime, timezone

# Conditional imports for the Google GenAI SDK
try:
    from google import genai
    from google.genai.errors import APIError as GenAI_APIError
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


def list_all_caches(client: genai.Client):
    """Lists all CachedContent resources created by the user."""
    print(f"{PURPLE}--- Listing All Cached Content (Caches) ---{RESET_COLOR}")

    caches_found = False
    try:
        for cache in client.caches.list(config={"page_size": 50}):
            caches_found = True

            # Format expiration time
            expire_time_str = "N/A"
            if cache.expire_time:
                # Convert timestamp to a readable datetime object
                dt_object = cache.expire_time.astimezone(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')
                expire_time_str = f"{CYAN}{dt_object}{RESET_COLOR}"

            print(f"[{cache.name}]")
            print(f"  Display Name: {cache.display_name}")
            print(f"  Model: {cache.model}")
            print(f"  Expiration Time: {expire_time_str}")
            print("-" * 40)

        if not caches_found:
            print(f"{GREEN}No CachedContent resources found.{RESET_COLOR}")

    except GenAI_APIError as e:
        print(f"{RED}API Error while listing caches: {e}{RESET_COLOR}")
    except Exception as e:
        print(f"{RED}An unexpected error occurred: {e}{RESET_COLOR}")


def delete_cache(client: genai.Client, cache_name: str):
    """Deletes a specific CachedContent resource."""
    print(f"\n{PURPLE}--- Deleting Cache: {cache_name} ---{RESET_COLOR}")
    try:
        client.caches.delete(name=cache_name)
        print(f"{GREEN}Successfully deleted cache: {cache_name}{RESET_COLOR}")
    except GenAI_APIError as e:
        print(f"{RED}Error deleting cache {cache_name}: {e}{RESET_COLOR}")
    except Exception as e:
        print(f"{RED}An unexpected error occurred: {e}{RESET_COLOR}")


def main():
    """Main function to initialize the client and run the cache management tools."""
    try:
        client = genai.Client()
    except Exception as e:
        print(
            f"{RED}Failed to initialize Gemini Client. Ensure you are authenticated and have the 'google-genai' library installed: {e}{RESET_COLOR}")
        sys.exit(1)

    # 1. List all current caches
    list_all_caches(client)

    # 2. Example of deleting a specific cache
    # NOTE: Replace this placeholder with an actual cache name from the list above (e.g., 'cachedContents/spec_...')
    EXAMPLE_CACHE_NAME = "cachedContents/placeholder-cache-12345"

    # WARNING: Uncomment the line below and replace the placeholder to delete a cache.
    # This will prevent future batch jobs using this specific cache name from running 
    # until a new one is created.
    # delete_cache(client, EXAMPLE_CACHE_NAME)


if __name__ == "__main__":
    main()
