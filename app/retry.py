import time
import random
from psycopg import errors


class RetryExhausted(Exception):
    pass


def run_transaction(pool, fn, max_retries=5, base_delay=0.05):
    for attempt in range(max_retries):
        try:
            with pool.connection() as conn:
                with conn.transaction():
                    return fn(conn)

        except errors.SerializationFailure:
            if attempt == max_retries - 1:
                raise RetryExhausted("too many conflicts")

            time.sleep(
                base_delay * (2 ** attempt)
                + random.uniform(0, base_delay)
            )