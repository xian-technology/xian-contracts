# Turn Based Games

Generic match registry for turn-based games and off-chain move/state
coordination.

## Status

`experimental`

## Contracts

- `src/con_turn_based_games.py`: generic match creation, joining, move logging,
  and two-party result acceptance for turn-based games

## Notes

- This package is intentionally generic. It does not encode chess, checkers, or
  go rules directly.
- The shared match manager records explicit participants, turn order, move
  references and accepted results.
- Use a nonblank operator account. A private game also requires a nonblank
  opponent so the invited player can accept or decline.
- The current scaffold also covers invited-opponent decline, participant
  resignation, and per-move reads so clients do not need to reconstruct those
  flows off-chain.
- Game-specific move validation belongs to the integrating application; the
  contract manages match lifecycle and participant agreement.
- A match has no time limit. If the opponent stops moving or rejects every
  result, it stays open. Do not tie a stake to the result without adding a
  deadline of your own.
- Move payloads are stored as references or compact strings, not full rich game
  state objects.

## Validation

- repo-wide lint and compile checks
- package-local automated tests for move storage and lifecycle transitions
