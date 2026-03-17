# Non-Technical User Guide

This bot watches analyst channels, saves each message, and tries to understand which messages opened, updated, or closed a trade.

Important rules:

- wins and losses count toward the official win rate
- breakeven, open, ambiguous, and cancelled trades do not count in the denominator
- moving a stop to breakeven does not count as a win
- possible DCA ideas do not change official numbers unless the add was clearly filled

When the bot is not confident, it does not guess. It sends the message to a review queue instead.

Monthly reports can show:

- each analyst's wins and losses
- the pooled server result
- breakeven, open, ambiguous, and cancelled counts for context
