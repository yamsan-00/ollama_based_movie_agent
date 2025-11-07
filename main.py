from system import MovieSystem
from utils import logger

def main():
    try:
        system = MovieSystem()
        system.start_background_scraper(interval_hours=12)

        print("Movie Information System")
        print("Type 'help' at any time for assistance\n")

        while True:
            try:
                choice = system.display_menu()

                if choice == '1':
                    system.search_movie_flow()

                elif choice == '2':
                    system.stop_background_scraper()
                    print("\nGoodbye!")
                    break
                elif choice.lower() == 'help':
                    print("\nHelp:")
                    print("1. Search Movie - Find information about any movie")
                    print("2. Exit - Close the application")
                else:
                    print("Invalid choice. Please try again.")
            except Exception as e:
                logger.error(f"Error in main loop: {e}")
                print("An error occurred. Please try again.")
                continue

    except Exception as e:
        logger.error(f"System error: {e}")
        print(f"System initialization failed: {e}")
    finally:
        if 'system' in locals():
            system.stop_background_scraper()

if __name__ == "__main__":
    main()