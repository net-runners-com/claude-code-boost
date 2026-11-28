"""CLI プラグインの実例。~/.config/websearch/plugins/ に置くと `websearch news <q>` が生える。

契約: モジュールは register(reg) を公開する。
  reg.command(name, handler, help=, positionals=[(name, argparse_kwargs)], options=[(flag, kwargs)])
  handler(args, core) -> list[hit dict]
"""


def register(reg):
    def h_news(a, core):
        return core.search_searxng(a.query, a.max or core.CONFIG["max_results"],
                                   categories=["news"], time_range=a.time or "week")
    reg.command("news", h_news, help="news-category search (last week by default)",
                positionals=[("query", {})])
