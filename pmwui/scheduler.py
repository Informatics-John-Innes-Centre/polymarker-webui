import threading
import mariadb
import logging
import time
from pmwui.db import get_pool

logger = logging.getLogger(__name__)


class Scheduler:
    workers: list[threading.Thread] = []
    running = False
    event = threading.Event()
    sem = threading.Semaphore()

    work = None

    app = None

    def __init__(self, app, work):
        self.app = app
        self.work = work
        self.workers.append(threading.Thread(target=self.worker))

    def db_resubmit_got_jobs(self):
        """Resubmit all 'GOT' jobs in the cmd_queue to 'SUB'"""
        with get_pool(self.app).get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    "UPDATE cmd_queue SET status=? WHERE status=?", ("SUB", "GOT")
                )
                logger.info(f"Resubmitted {cursor.rowcount} job(s)")
                conn.commit()

    def worker(self):
        while self.running:
            logger.info("Scheduler is running")
            try:
                job = self.get()
            except mariadb.ProgrammingError:
                logger.error(
                    "Failed to get job for scheduler, database must not be ready."
                )
                time.sleep(10)
                continue

            if job is not None:
                try:
                    with get_pool(self.app).get_connection() as conn:
                        self.work(
                            conn,
                            self.app.config["UPLOAD_DIR"],
                            self.app.config["RESULTS_DIR"],
                            job[1],
                            self.app,
                        )
                except Exception:
                    logger.exception(f"An error occured while executing job: {job}.")
                finally:
                    self.delete(job[0])
            else:
                logger.info("Scheduling is waiting for work")
                self.event.wait()

    def poke(self):
        self.event.set()
        self.event.clear()

    def start(self):
        logger.info("Starting scheduler")
        self.running = True
        self.workers[0].start()
        self.poke()

    def stop(self):
        logger.info("Stopping scheduler")
        self.running = False
        self.poke()
        self.workers[0].join()

    def get(self):
        self.sem.acquire(blocking=True)
        try:
            with get_pool(self.app).get_connection() as conn:
                with conn.cursor() as cursor:
                    cursor.execute("SELECT * FROM cmd_queue WHERE status=?", ("SUB",))
                    result = cursor.fetchone()
                    if result is not None:
                        cursor.execute(
                            "UPDATE cmd_queue SET status=? WHERE id=?",
                            ("GOT", result[0]),
                        )
                        conn.commit()
        finally:
            self.sem.release()
        return result

    def submit(self, cmd):
        logger.info(f"Submitting job {cmd}")
        with get_pool(self.app).get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO cmd_queue(cmd, status) VALUES (?, ?)", (cmd, "SUB")
                )
                conn.commit()

    def delete(self, cmd):
        with get_pool(self.app).get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("DELETE FROM cmd_queue WHERE id=?", (cmd,))
                conn.commit()

    def update(self, cmd, status):
        with get_pool(self.app).get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    "UPDATE cmd_queue SET status=? WHERE id=?", (status, cmd)
                )
                conn.commit()

    def qcount(self):
        with get_pool(self.app).get_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("SELECT COUNT(*) FROM cmd_queue")
                qcount = cursor.fetchone()[0]
        return qcount
