try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from flask import Flask
from flask_cors import CORS
from routes.movie_api import movie_bp
from routes.auth_api import auth_bp
from routes.agent_api import agent_bp
from utils.db_helper import init_db

app = Flask(__name__)
CORS(app)

app.register_blueprint(movie_bp)
app.register_blueprint(auth_bp)
app.register_blueprint(agent_bp)
init_db()

if __name__ == '__main__':
    print("Movie backend started: http://127.0.0.1:5000")
    app.run(debug=True)