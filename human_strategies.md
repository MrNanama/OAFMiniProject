\## HUMAN-1: Three-Day Pre-Month-End Pressure Window



Changed parameters: "pre\_days": 3. All other parameters at baseline: stock = SPY, bond = TLT, signal\_offset = 6, primary\_account = C. Complexity penalty 0.1 (p = 1; bond is not counted).



Economic rationale: If pension rebalancing trades are executed mainly in the last few trading days before month-end, a three-day pressure window captures the selling pressure with less unrelated noise from earlier in the month.



Corresponding branch: H2\_timing



Expected: S (Account C) is higher than the baseline S (−0.18) after the penalty. Account C has a positive mean net excess return per event.



Fails if: S is not higher than −0.18; or Account C's mean net return is not positive; or, in events.csv, the mean of A\_net\_bps in bond-led months (direction = −1) is not positive, which would suggest the pressure-window result comes from a fixed month-end Treasury effect rather than rebalancing.



Event-count check: all months, calendar events. About 72 events in each fold: 2003–2008 and 2009–2014 from the ETF run, 1997–2002 from the harness's Vanguard-fund rerun of the same configuration. All well above 20.



\## HUMAN-2: Quarter-End Rebalancing Pressure



Changed parameters: "signal": "qtd\_drift"; "months": "quarter\_end". All other parameters at baseline: stock = SPY, bond = TLT, primary\_account = C. Complexity penalty 0.2 (p = 2; bond is not counted).



Economic rationale: Funds that rebalance quarterly respond to the drift accumulated over the whole quarter, so on quarter-end dates the quarter-to-date stock–bond return difference measures the required trade better than the month-to-date difference.



Corresponding branch: quarterly



Expected: S (Account C) is higher than the baseline S (−0.18) after the penalty. Account C has a positive mean net excess return on quarter-end events.



Fails if: S is not higher than −0.18; or Account C's mean net return is not positive; or, in events.csv, the mean of A\_net\_bps in bond-led quarters (direction = −1) is not positive.



Event-count check: about 24 quarter-end events in each fold (2003–2008 and 2009–2014 from the ETF run, 1997–2002 from the Vanguard-fund rerun), just above the 20-event minimum. If any events are dropped, a fold could fall below 20; check the fold event counts in the trial output.

