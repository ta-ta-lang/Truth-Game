import os
import random
from flask import Flask, render_template, request
from flask_socketio import SocketIO, join_room, emit

app = Flask(__name__)
app.config['SECRET_KEY'] = 'secret_party_key_123'
socketio = SocketIO(app, cors_allowed_origins="*")

# --- Question Pools ---
QUESTIONS_3_PLUS = [
    "If you had to kiss someone that is playing with you right now who would it be?",
    "Who is the most attractive person in your opinion that you are playing with right now?",
    "Have you ever had a crush on anyone playing with you right now?",
    "How old were you when you had your first kiss?",
    "What is your current relationship status?",
    "Have you ever had a crush on your close friend’s bf/gf?",
    "Have you ever made up a rumor about your ex/enemy?",
    "Have you ever ruined 2 peoples romantic relationship?",
    "What is the biggest age gap you’ve ever seen?",
    "What is the biggest age gap you’ve been in?",
    "Have you ever had a crush on a teacher?",
    "Who is your celebrity crush?",
    "Who is your current crush? (Name and description)",
    "If you had to date a celebrity the same gender as you who would you choose?",
    "Have you ever stalked someone that you are playing with right now?"
]

QUESTIONS_2_PLAYER = [
    "How old were you when you had your first kiss?",
    "What is your current relationship status?",
    "Have you ever had a crush on your close friend’s bf/gf?",
    "Have you ever made up a rumor about your ex/enemy?",
    "Have you ever ruined 2 peoples romantic relationship?",
    "What is the biggest age gap you’ve ever seen?",
    "What is the biggest age gap you’ve been in?",
    "Have you ever had a crush on a teacher?",
    "Who is your celebrity crush?",
    "Who is your current crush? (Name and description)",
    "If you had to date a celebrity the same gender as you who would you choose?",
    "Have you ever had a crush on the person you are playing with right now?",
    "What is the biggest red flag in the person you are playing with right now?",
    "What is the biggest green flag in the person you are playing with right now?",
    "What is one secret about the person you are playing with right now that you should’ve told them but you didn’t (until now)"
]

# --- Global Game State ---
# Single room support for simplicity. 
game_room = {
    "players": {},       # sid: name
    "host_sid": None,
    "state": "lobby",    # lobby, answering, voting
    "questions": [],
    "current_question": "",
    "answers": [],       # list of {"player": name, "answer": text}
    "current_vote_idx": 0
}

@app.route('/')
def index():
    return render_template('index.html')

@socketio.on('join_game')
def handle_join(data):
    name = data.get('name', '').strip()
    if not name:
        return
    
    join_room("main_room")
    game_room["players"][request.sid] = name
    
    # First player to join becomes the host
    if not game_room["host_sid"]:
        game_room["host_sid"] = request.sid
        emit('host_status', {'isHost': True})
    else:
        emit('host_status', {'isHost': False})

    # Broadcast updated player list
    emit('update_players', list(game_room["players"].values()), to="main_room")
    emit('sync_state', {'state': game_room["state"]}, to=request.sid)

@socketio.on('start_game')
def handle_start():
    if request.sid != game_room["host_sid"]:
        return
    
    num_players = len(game_room["players"])
    if num_players < 2:
        emit('error', 'You need at least 2 players to start!')
        return

    # Select proper pool
    pool = QUESTIONS_2_PLAYER if num_players == 2 else QUESTIONS_3_PLUS
    game_room["questions"] = list(pool)
    random.shuffle(game_room["questions"])
    
    advance_to_next_question()

def advance_to_next_question():
    if not game_room["questions"]:
        # Refill if out of questions
        num_players = len(game_room["players"])
        pool = QUESTIONS_2_PLAYER if num_players == 2 else QUESTIONS_3_PLUS
        game_room["questions"] = list(pool)
        random.shuffle(game_room["questions"])

    game_room["current_question"] = game_room["questions"].pop()
    game_room["state"] = "answering"
    game_room["answers"] = []
    game_room["current_vote_idx"] = 0

    socketio.emit('game_started', {
        'question': game_room["current_question"]
    }, to="main_room")

@socketio.on('submit_answer')
def handle_submission(data):
    player_name = game_room["players"].get(request.sid)
    answer_text = data.get('answer', '').strip()
    
    if not player_name or len(answer_text) < 10:
        emit('error', 'Answer too short! Provide a detailed description.')
        return

    # Prevent double submissions
    if any(a['player'] == player_name for a in game_room["answers"]):
        return

    game_room["answers"].append({"player": player_name, "answer": answer_text})
    
    # Notify room how many answers are in
    socketio.emit('answer_received', {'count': len(game_room["answers"])}, to="main_room")

    # If everyone answered, move to voting phase
    if len(game_room["answers"]) == len(game_room["players"]):
        random.shuffle(game_room["answers"]) # Blind shuffle
        game_room["state"] = "voting"
        send_current_vote_card()

def send_current_vote_card():
    idx = game_room["current_vote_idx"]
    if idx < len(game_room["answers"]):
        current_card = game_room["answers"][idx]
        socketio.emit('start_voting_turn', {
            'answer': current_card['answer'],
            'players': list(game_room["players"].values()),
            'index': idx + 1,
            'total': len(game_room["answers"])
        }, to="main_room")
    else:
        # All answers voted on! Round over
        game_room["state"] = "round_end"
        socketio.emit('round_ended', to="main_room")

@socketio.on('reveal_answer')
def handle_reveal():
    if request.sid != game_room["host_sid"]:
        return
    idx = game_room["current_vote_idx"]
    actual_author = game_room["answers"][idx]['player']
    socketio.emit('author_revealed', {'author': actual_author}, to="main_room")

@socketio.on('next_vote')
def handle_next_vote():
    if request.sid != game_room["host_sid"]:
        return
    game_room["current_vote_idx"] += 1
    send_current_vote_card()

@socketio.on('next_round')
def handle_next_round():
    if request.sid != game_room["host_sid"]:
        return
    advance_to_next_question()

@socketio.on('disconnect')
def handle_disconnect():
    if request.sid in game_room["players"]:
        del game_room["players"][request.sid]
        if request.sid == game_room["host_sid"]:
            # Pass host to someone else
            game_room["host_sid"] = next(iter(game_room["players"])), None if game_room["players"] else None
        socketio.emit('update_players', list(game_room["players"].values()), to="main_room")

if __name__ == '__main__':
    socketio.run(app, debug=True, host='0.0.0.0', port=5000)
