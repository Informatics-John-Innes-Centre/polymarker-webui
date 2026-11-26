import logging
import os
import sys
import mariadb

from flask import Flask, jsonify
from flask_mail import Mail

from pmwui.polymarker import run_pm
from pmwui.scheduler import Scheduler

from dotenv import load_dotenv


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    load_dotenv()
    app.config.from_mapping(
        SECRET_KEY=os.getenv("SECRET_KEY", "dev"),
        DATABASE_HOST=os.getenv("DATABASE_HOST", "localhost"),
        DATABASE_USER=os.getenv("DATABASE_USER", "polymarker"),
        DATABASE_PASSWORD=os.getenv("DATABASE_PASSWORD", ""),
        DATABASE_NAME=os.getenv("DATABASE_NAME", "polymarker_webui_dev"),
        UPLOAD_DIR=os.path.join(app.instance_path, os.getenv("UPLOAD_DIR", "uploads")),
        RESULTS_DIR=os.path.join(
            app.instance_path, os.getenv("RESULTS_DIR", "results")
        ),
    )

    if test_config is None:
        app.config.from_pyfile("config.py", silent=True)
    else:
        app.config.from_mapping(test_config)

    try:
        os.makedirs(app.instance_path, exist_ok=True)
        os.makedirs(app.config["UPLOAD_DIR"])
        os.makedirs(app.config["RESULTS_DIR"])
    except OSError:
        pass  # todo: handle this

    app.mail = Mail(app)

    @app.route("/ver")
    def version():
        import importlib.metadata

        ver = importlib.metadata.version("pmwui")
        return jsonify({"version": ver})

    from . import db

    db.init_app(app)

    from . import api

    app.register_blueprint(api.bp)

    from . import base

    app.register_blueprint(base.bp)
    app.add_url_rule("/", endpoint="index")

    # Create mariadb connection pool and attach it to the app
    app.scheduler = Scheduler(app, run_pm)

    try:
        app.scheduler.db_resubmit_got_jobs()
    except mariadb.ProgrammingError:
        logger.warning(
            "Failed to resubmit got jobs, database may not have been initialised."
        )

    # hack to prevent the scheduler running for setup commands (not ideal)
    if not ("init" in sys.argv or "import" in sys.argv or "gc" in sys.argv):
        app.scheduler.start()

    return app
