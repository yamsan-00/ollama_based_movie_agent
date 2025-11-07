import logging
import time
from functools import wraps
from configs import VERBOSE_LOGGING

# Timing decorator
def timeit(func):
    @wraps(func)
    def timeit_wrapper(*args, **kwargs):
        if not VERBOSE_LOGGING:
            return func(*args, **kwargs)
        start_time = time.perf_counter()
        result = func(*args, **kwargs)
        end_time = time.perf_counter()
        total_time = end_time - start_time
        if total_time > 0.5:
            logger.info(f"Operation '{func.__name__}' took {total_time:.2f} seconds")
        return result
    return timeit_wrapper

# Custom exceptions
class MovieSystemError(Exception): pass
class APIError(MovieSystemError): pass
class DatabaseError(MovieSystemError): pass
class ScrapingError(MovieSystemError): pass
class LLMError(MovieSystemError): pass

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('../movie_system.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__) 