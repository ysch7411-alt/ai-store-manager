"""Call conversation state machine.

Manages the states of a voice call conversation, tracking transitions
between INIT, GREETING, LISTENING, THINKING, SPEAKING, INTERRUPTED,
SILENCE_TIMEOUT, and ENDED states. Designed to be called from audio
callbacks (e.g. VAD events, AI speech events).
"""

from __future__ import annotations

from enum import Enum, auto

import structlog


class ConversationState(Enum):
    """States of a call conversation."""

    INIT = auto()
    """Initial state before any interaction occurs."""

    GREETING = auto()
    """AI is delivering its greeting / opening message."""

    LISTENING = auto()
    """AI is listening for user speech."""

    THINKING = auto()
    """AI is processing after user finished speaking; no reply yet."""

    SPEAKING = auto()
    """AI is actively speaking to the user."""

    INTERRUPTED = auto()
    """User started speaking while AI was speaking — barge-in detected."""

    SILENCE_TIMEOUT = auto()
    """No speech detected for longer than the configured silence threshold."""

    ENDED = auto()
    """Call has been terminated."""


class StateManager:
    """Call conversation state machine.

    Receives events from audio callbacks and transitions between states
    accordingly. Each callback returns the new state so callers can act
    on the transition.

    Example::

        manager = StateManager()
        assert manager.current == ConversationState.INIT

        # AI starts greeting
        state = manager.on_ai_speech_start()
        assert state == ConversationState.GREETING

        # User interrupts
        state = manager.on_user_speech_start()
        assert state == ConversationState.INTERRUPTED
    """

    # ------------------------------------------------------------------
    # Allowed transitions.  Used both for validation and as a quick reference.
    #
    # Format: source_state → set of allowed target states for each event.
    # If an event arrives while in a state not listed as a key for that
    # event the transition is considered a no-op (logged at warning level).
    # ------------------------------------------------------------------

    _TRANSITIONS: dict[str, dict[ConversationState, ConversationState]] = {
        # ── user speech start ───────────────────────────────────────
        "user_speech_start": {
            ConversationState.INIT:           ConversationState.LISTENING,
            ConversationState.GREETING:       ConversationState.LISTENING,
            ConversationState.LISTENING:      ConversationState.LISTENING,
            ConversationState.THINKING:       ConversationState.LISTENING,
            ConversationState.SPEAKING:       ConversationState.INTERRUPTED,
            ConversationState.INTERRUPTED:    ConversationState.INTERRUPTED,
            ConversationState.SILENCE_TIMEOUT: ConversationState.LISTENING,
        },
        # ── user speech end ─────────────────────────────────────────
        "user_speech_end": {
            ConversationState.LISTENING:   ConversationState.THINKING,
            ConversationState.INTERRUPTED: ConversationState.THINKING,
        },
        # ── AI speech start ─────────────────────────────────────────
        "ai_speech_start": {
            ConversationState.INIT:     ConversationState.GREETING,
            ConversationState.THINKING: ConversationState.SPEAKING,
        },
        # ── AI speech end ───────────────────────────────────────────
        "ai_speech_end": {
            ConversationState.GREETING:    ConversationState.LISTENING,
            ConversationState.SPEAKING:    ConversationState.LISTENING,
            ConversationState.INTERRUPTED: ConversationState.LISTENING,
        },
        # ── silence timeout ─────────────────────────────────────────
        "silence_timeout": {
            ConversationState.INIT:      ConversationState.SILENCE_TIMEOUT,
            ConversationState.LISTENING: ConversationState.SILENCE_TIMEOUT,
        },
        # ── call end (terminal) ─────────────────────────────────────
        "call_end": {
            ConversationState.INIT:             ConversationState.ENDED,
            ConversationState.GREETING:         ConversationState.ENDED,
            ConversationState.LISTENING:        ConversationState.ENDED,
            ConversationState.THINKING:         ConversationState.ENDED,
            ConversationState.SPEAKING:         ConversationState.ENDED,
            ConversationState.INTERRUPTED:      ConversationState.ENDED,
            ConversationState.SILENCE_TIMEOUT:  ConversationState.ENDED,
        },
    }

    # ------------------------------------------------------------------
    def __init__(self) -> None:
        """Initialise the state machine in the INIT state."""
        self._state: ConversationState = ConversationState.INIT
        self._logger = structlog.get_logger(__name__)

    # -- public properties -------------------------------------------------

    @property
    def current(self) -> ConversationState:
        """Return the current conversation state."""
        return self._state

    # -- public callback methods -------------------------------------------

    def on_user_speech_start(self) -> ConversationState:
        """Handle user speech start (VAD onset).

        Transitions:

        * INIT / GREETING / THINKING / SILENCE_TIMEOUT → **LISTENING**
        * LISTENING → LISTENING (no change; user continues speaking)
        * SPEAKING → **INTERRUPTED** (barge-in)
        * INTERRUPTED → INTERRUPTED (already interrupted)

        Returns:
            The new (or unchanged) conversation state.
        """
        return self._transition("user_speech_start")

    def on_user_speech_end(self) -> ConversationState:
        """Handle user speech end (VAD silence / end-of-utterance).

        Transitions:

        * LISTENING / INTERRUPTED → **THINKING**

        Returns:
            The new conversation state.
        """
        return self._transition("user_speech_end")

    def on_ai_speech_start(self) -> ConversationState:
        """Handle AI speech start (first TTS audio / response chunk).

        Transitions:

        * INIT → **GREETING**
        * THINKING → **SPEAKING**

        Returns:
            The new conversation state.
        """
        return self._transition("ai_speech_start")

    def on_ai_speech_end(self) -> ConversationState:
        """Handle AI speech end (TTS completed / response finished).

        Transitions:

        * GREETING / SPEAKING / INTERRUPTED → **LISTENING**

        Returns:
            The new conversation state.
        """
        return self._transition("ai_speech_end")

    def on_silence_timeout(self) -> ConversationState:
        """Handle silence timeout (no speech for longer than threshold).

        Transitions:

        * INIT / LISTENING → **SILENCE_TIMEOUT**

        Returns:
            The new conversation state.
        """
        return self._transition("silence_timeout")

    def on_call_end(self) -> ConversationState:
        """Handle call end (hang-up / disconnect).

        This is a terminal transition — any state maps to **ENDED**.

        Subsequent events after ENDED are no-ops logged at warning level.

        Returns:
            The new conversation state (always **ENDED**).
        """
        return self._transition("call_end")

    # -- internal ----------------------------------------------------------

    def _transition(self, event: str) -> ConversationState:
        """Validate and perform a state transition.

        Args:
            event: Name of the event (key into ``_TRANSITIONS``).

        Returns:
            The new state (or current state if the transition is a no-op).
        """
        transitions = self._TRANSITIONS.get(event, {})
        prev = self._state

        if prev not in transitions:
            self._logger.warning(
                "Ignored event — no transition defined",
                event=event,
                current_state=prev.name,
            )
            return prev

        new_state = transitions[prev]

        if new_state == prev:
            # Self-loop — log at debug level (expected behaviour).
            self._logger.debug(
                "State self-loop",
                event=event,
                state=prev.name,
            )
        else:
            self._state = new_state
            self._logger.info(
                "State transition",
                event=event,
                previous=prev.name,
                current=new_state.name,
            )

        return self._state
