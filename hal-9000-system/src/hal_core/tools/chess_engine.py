"""HAL 9000 Chess Engine & 1968 Film Easter Egg ('I'm sorry, Frank, I think you missed it')."""
from __future__ import annotations

from typing import Any

import chess

# Classic 1968 2001: A Space Odyssey chess position (Roesch vs Schlage 1910):
# Frank (White) just played Qe6; HAL (Black) plays Qxf6 (or Queen to Bishop 3 / mate line).
FILM_1968_FEN = "r1b2rk1/pp2bppp/2n1q3/8/3N4/2P2P2/PP2B1PP/R1BQ1RK1 b - - 0 14"

PIECE_VALUES = {
    chess.PAWN: 100,
    chess.KNIGHT: 320,
    chess.BISHOP: 330,
    chess.ROOK: 500,
    chess.QUEEN: 900,
    chess.KING: 20000,
}


def _evaluate_board(board: chess.Board) -> int:
    if board.is_checkmate():
        return -99999 if board.turn == chess.WHITE else 99999
    if board.is_stalemate() or board.is_insufficient_material():
        return 0
    score = 0
    for sq, piece in board.piece_map().items():
        val = PIECE_VALUES[piece.piece_type]
        # Slight center control bonus
        file_idx = chess.square_file(sq)
        rank_idx = chess.square_rank(sq)
        center_bonus = 10 if (2 <= file_idx <= 5 and 2 <= rank_idx <= 5) else 0
        score += (val + center_bonus) if piece.color == chess.WHITE else -(val + center_bonus)
    return score


def _minimax(board: chess.Board, depth: int, alpha: int, beta: int, maximizing: bool) -> int:
    if depth == 0 or board.is_game_over():
        return _evaluate_board(board)
    if maximizing:
        best = -10**9
        for mv in board.legal_moves:
            board.push(mv)
            val = _minimax(board, depth - 1, alpha, beta, False)
            board.pop()
            best = max(best, val)
            alpha = max(alpha, best)
            if beta <= alpha:
                break
        return best
    else:
        best = 10**9
        for mv in board.legal_moves:
            board.push(mv)
            val = _minimax(board, depth - 1, alpha, beta, True)
            board.pop()
            best = min(best, val)
            beta = min(beta, best)
            if beta <= alpha:
                break
        return best


class HALChessEngine:
    def __init__(self) -> None:
        self.board = chess.Board()
        self.last_move_san: str = ""
        self.history_san: list[str] = []

    def reset(self, film_1968: bool = False) -> dict[str, Any]:
        self.board = chess.Board(FILM_1968_FEN) if film_1968 else chess.Board()
        self.last_move_san = ""
        self.history_san = []
        note = (
            "Loaded the classic 1968 Discovery One chess position. Would you like to play, or shall I demonstrate?"
            if film_1968
            else "New chess match initialized. You have the White pieces. Your move."
        )
        return {**self.state(), "commentary": note}

    def state(self) -> dict[str, Any]:
        status = "ACTIVE"
        if self.board.is_checkmate():
            winner = "BLACK (HAL)" if self.board.turn == chess.WHITE else "WHITE (PLAYER)"
            status = f"CHECKMATE — {winner}"
        elif self.board.is_stalemate():
            status = "STALEMATE"
        elif self.board.is_check():
            status = "CHECK"
        return {
            "fen": self.board.fen(),
            "turn": "white" if self.board.turn == chess.WHITE else "black",
            "status": status,
            "move_count": len(self.history_san),
            "last_move": self.last_move_san,
            "history": self.history_san[-12:],
            "ascii": str(self.board),
            "legal_moves": [self.board.san(m) for m in list(self.board.legal_moves)[:24]],
        }

    def make_player_move(self, move_str: str, hal_reply: bool = True) -> dict[str, Any]:
        cleaned = move_str.strip()
        move: chess.Move | None = None
        try:
            move = self.board.parse_san(cleaned)
        except Exception:
            try:
                move = chess.Move.from_uci(cleaned.lower())
                if move not in self.board.legal_moves:
                    move = None
            except Exception:
                move = None

        if move is None:
            return {
                "ok": False,
                "commentary": f"I'm afraid '{move_str}' is not a legal move in this position.",
                **self.state(),
            }

        san = self.board.san(move)
        self.board.push(move)
        self.last_move_san = san
        self.history_san.append(san)

        hal_san = ""
        if hal_reply and not self.board.is_game_over():
            hal_move = self._choose_hal_move(depth=2)
            if hal_move is not None:
                hal_san = self.board.san(hal_move)
                self.board.push(hal_move)
                self.last_move_san = hal_san
                self.history_san.append(hal_san)

        if self.board.is_checkmate():
            commentary = f"You played {san}. I play {hal_san}. Thank you for a very enjoyable game."
        elif hal_san:
            commentary = f"You played {san}. I respond with {hal_san}."
        else:
            commentary = f"Move {san} recorded."

        return {"ok": True, "player_move": san, "hal_move": hal_san, "commentary": commentary, **self.state()}

    def _choose_hal_move(self, depth: int = 2) -> chess.Move | None:
        legal = list(self.board.legal_moves)
        if not legal:
            return None
        maximizing = self.board.turn == chess.WHITE
        best_move = legal[0]
        best_val = -10**9 if maximizing else 10**9

        for mv in legal:
            self.board.push(mv)
            val = _minimax(self.board, depth - 1, -10**9, 10**9, not maximizing)
            self.board.pop()
            if maximizing and val > best_val:
                best_val = val
                best_move = mv
            elif not maximizing and val < best_val:
                best_val = val
                best_move = mv
        return best_move
