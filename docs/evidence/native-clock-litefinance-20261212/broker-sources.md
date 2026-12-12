# Broker-published clock information, accessed 2026-12-12

- [LiteFinance terminal-time FAQ, 4.16](https://www.litefinance.org/support/faq/): the published general schedule is GMT+3 from the last Sunday in March through the last Sunday in October, and GMT+2 otherwise.
- [March 2026 schedule notice](https://www.litefinance.org/company/detail/news/108285/): the company announced a GMT+2 to GMT+3 server-time change on 29 March 2026.
- [April 2026 MT5 demo maintenance notice](https://www.litefinance.org/company/detail/news/108519/): the notice explicitly identifies MT5 demo server time as GMT+3 for the maintenance period on 4 April 2026.
- [October 2026 winter-time notice](https://www.litefinance.org/company/detail/news/109315/): the company announced a one-hour backward server-time shift on 25 October 2026.

These authenticated public statements are relevant independent evidence, but they do not supply exact transition instants, independently timestamp the sampled ticks, or establish that the specific LiteFinance-MT5-Demo historical feed and the worker/Python integer representation follow that schedule throughout the desired range. They do not prove interval coverage or resolve the repeated autumn coordinate. Do not construct anchors by treating the announced schedule as observed data, mark native UTC verified, or enable FX conversion on this basis alone. Obtain feed-specific confirmation and bounded independent anchors for the intended range.
