import re, html, os, sys


# ## 確認用ページのひな形
#
# | プレースホルダ | 置換先 |
# |---|---|
# | `__TITLE__` | `<title>` に入るページのタイトル(最初の `#` の見出し。なければ ID) + `(確認用)` |
# | `__CSS__` | CSS のファイル名 |
# | `__JS__` | JavaScript のファイル名 |
# | `__FRAGMENT__` | `build` の結果(HTML の断片) |
PREVIEW = r"""<!doctype html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__(確認用)</title>
<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css" rel="stylesheet">
<link href="__CSS__" rel="stylesheet">
<script>
// 確認用: 計算式(TeX)を MathJax で描画する(本番ページ側の仕組みがある場合は不要)
window.MathJax = { tex: { inlineMath: [], displayMath: [['\\\\[', '\\\\]']] } };
</script>
<script src="https://cdn.jsdelivr.net/npm/mathjax@3.2.2/es5/tex-chtml.js" async></script>
</head>
<body class="container-fluid">
__FRAGMENT__
<script>
// 確認用: 本番ページが持つ createTableSearch の代わりの簡易版(タグ・キーワードの絞り込みだけ)
if (typeof createTableSearch === 'undefined') {
    window.createTableSearch = (o) => {
        const app = document.getElementById(o.appId), q = document.getElementById(o.inputId);
        const cnt = document.getElementById(o.countId), clr = document.getElementById(o.clearId);
        const rows = [...app.querySelectorAll(o.rowSelector)];
        const sel = new Set();
        const norm = (s) => s.normalize('NFKC').toLowerCase();
        const run = () => {
            const words = norm(q.value).split(/\\s+/).filter(Boolean);
            let n = 0;
            rows.forEach((r) => {
                const tags = r.getAttribute(o.rowTagsAttr).split('|');
                const ok = [...sel].every((t) => tags.includes(t)) && words.every((w) => norm(r.textContent).includes(w));
                r.hidden = !ok; if (ok) n++;
            });
            app.querySelectorAll('[' + o.tagAttr + ']').forEach((b) => b.classList.toggle('active', sel.has(b.getAttribute(o.tagAttr))));
            cnt.textContent = n + ' / ' + rows.length + ' 件';
        };
        app.addEventListener('click', (e) => {
            const b = e.target.closest('[' + o.tagAttr + ']');
            if (!b) return;
            const t = b.getAttribute(o.tagAttr);
            sel.has(t) ? sel.delete(t) : sel.add(t);
            run();
        });
        q.addEventListener('input', run);
        clr.addEventListener('click', () => { sel.clear(); q.value = ''; run(); });
        run();
    };
}
</script>
<script src="__JS__"></script>
</body>
</html>
"""


class TableMD2HTML:
    r"""
    ## Markdown の表を、タグ検索付きの Bootstrap 用 HTML・CSS・JavaScript に変換するクラス

    `bookkeeping` 用の `BookkeepingMD2HTML` を一般化したもの。
    表の列は `get_column` で設定し、ID・クラス名は Markdown の `#`(最初の1つ)から決める。

    | メソッド | 役割 |
    |---|---|
    | `__init__` | パスの解決・テンプレートの読み込み・ID の決定 |
    | `find_src` | `src` を省略したとき、スクリプトのフォルダから Markdown を1つ探す |
    | `get_column` | Markdown の表に必要な列(列名のリスト)を設定する |
    | `set_listbox` | リストボックスに入れたい列(列名のリスト)を設定する |
    | `find_title` | Markdown の最初の `#` の見出しを探す |
    | `make_id` | 見出しの文字列から、ID に使える文字列を作る |
    | `plain` | HTML タグを除いた検索用の文字列にする |
    | `title_attr` | 分類タグの `title` 属性の文字列を作る |
    | `split_cells` | 表の1行を、セルのリストに分ける(`\|` は区切りにしない) |
    | `parse` | Markdown を、見出しの経路つきの行データに変換する |
    | `mark_term` | 1列目の先頭の印(`#`)を外し、その用語をタグ(用語タグ)として登録する |
    | `class_tree` | 見出しと用語タグの経路から、分類の木(入れ子)を作り、タグ名の衝突を調べる |
    | `tags_of` | 行ごとにタグを決める(見出しの経路 + 自身の用語タグ + `タグ` 列) |
    | `check_clean` | 残っていてはいけない文字列(`clean_ng`)がないか確認する |
    | `check_tags` | 特徴タグが、他の列の内容と食い違っていないか確認する(食い違いは警告) |
    | `md_inline` | セル内の Markdown(`**…**` と `` `…` ``)を HTML にする |
    | `add_element` | 表のセルにネストして入れ込む HTML を、後から追加する |
    | `load_fragments` | 追加された断片(ファイル・文字列)を、差し込みの1件ずつに分ける |
    | `inject` | 断片を、指示された行・列のセルにネストして入れ込む |
    | `listbox_of` | 行ごとに、リストボックスに入れる項目(`-` と空は除く)を取り出す |
    | `listbox_html` | 上部のリストボックス(`<select>`)を作る |
    | `row_html` | 1行分の `<tr>` を作る |
    | `group` | 上部のタグボタン群(特徴)を作る |
    | `class_group` | 上部の分類ボタン群を、木の形(入れ子・インデント)にして作る |
    | `build` | HTML 全体を組み立てて文字列で返す |
    | `save_html` | HTML の断片を書き出す |
    | `save_css` | CSS を書き出す |
    | `save_js` | JavaScript を書き出す |
    | `save` | 上の3つをまとめて書き出す |
    | `save_preview` | 単体で開ける確認用ページを書き出す(任意。数式も描画する) |

    ## Markdown に書くもの

    HTML に取り込むのは、**見出し・見出しの説明(`- title:`)・Markdown の表だけ**。それ以外(箇条書き・説明文・コードブロックなど)は無視する。

    | 要素 | 書き方 | 変換後 |
    |---|---|---|
    | `# 名前` | 最初の1つが、プロジェクト名。ID・クラス名のもとになる | 下の「ID の決まり」を参照。それ以外の `#` は、見出しの経路を空にするだけ |
    | `## 大分類` | 大分類の見出し | 分類タグ(大分類)になる |
    | `### 分類` 以降 | `#` の数だけ深くなる(`#####` や `############` も可) | 分類タグになる(木の中で、1つ上の分類の下に入る) |
    | `- title:説明` | 見出し(`##` 以降)のすぐ下の行に書く(間の空行は可。全角の `：` も可) | その分類タグのボタンとバッジに `title` 属性が付く |
    | `#用語` | 1列目の先頭に `#` を付けた行(例: `#現金出納帳`) | その用語が、見出しと同じようにタグ(用語タグ)になる |
    | 表 | `get_column` で設定した列。1行目(見出し行)は列名と一致していなければエラー。区切り行(`\| --- \|`)は読み飛ばす | 1つの表にまとめる |
    | `` `コード` `` | セル内のバッククォート | `<code>コード</code>`(中身は HTML エスケープ) |
    | `**強調**` | セル内の強調 | `<strong>強調</strong>` |

    ## リストボックスの決まり

    `set_listbox` で渡した列は、表には出さず、上部の1つのリストボックス(`<select>`)の項目になる(`タグ` 列と同じ扱い)。
    選ぶと、その項目を持つ行だけに絞り込む(選べるのは1つだけ。先頭の「指定なし」で解除)。

    | 決まり | 内容 |
    |---|---|
    | 項目にするもの | 列のセルの文字列(`` `…` ``・`**…**` は外した表示用の文字列) |
    | 項目にしないもの | セルが `-` または空の行(その行は、その列では何も追加しない) |
    | 項目の並び | 最初に出てきた順。複数の列を渡したときも、1つのリストボックスにまとめる |
    | 同じ文字列 | 1つの項目にまとめる(同じ文字列の行は、すべて絞り込みに残る) |
    | 行・タグとの関係 | 項目の文字列は、行の `data-tags` にだけ加わる(行のバッジ・上部のタグボタンには出さない) |
    | 名前の重複 | 見出し・用語タグ・特徴のタグ名と同じ文字列、または `\|` を含む文字列はエラー |
    | 列の条件 | 1列目と `タグ` 列は指定できない。同じ列を2回は渡せない |
    | 表ごとの違い | 渡した列は、表ごとにあってもなくてもよい(ない表の行は、その列が空として扱われ、項目に入らない)。並びも表ごとに自由 |
    | `get_column` にない列 | 渡してもエラーにしない。表にあれば読む。どの表にもなければ、`build` が警告する(列名の誤字の検出) |

    ## ID の決まり

    | 項目 | 内容 |
    |---|---|
    | 元になる文字列 | 引数 `app_id`。なければ最初の `#` の見出し。それもなければ(または英数字・`-`・`_` が1つもなければ)入力ファイルの名前(拡張子なし) |
    | 使える文字 | 英数字・`-`・`_`。それ以外の連続は `-` に置き換える。先頭が数字なら `p` を付ける |
    | 例 | `# projectA` なら `projectA` |

    | プレースホルダ | 置換先 | 使う場所 |
    |---|---|---|
    | `__ID__` | ID(例: `projectA`) | HTML・CSS・JavaScript のテンプレート。`#__ID__-app` `__ID__-q` `.__ID__-nested` など |
    | `__TITLE__` | 最初の `#` の見出し(なければ ID)。HTML エスケープ済み | HTML テンプレートの先頭の見出し(`<h2>`) |
    | `__NAME__` | 1列目の列名 | HTML テンプレートの見出し行 |
    | `__HEAD__` | 2列目以降(`タグ` 列を除く)の `<th>` の並び | HTML テンプレートの見出し行 |
    | `__LISTBOX__` | 上部のリストボックス(`set_listbox` を呼ばなければ空) | HTML テンプレート |
    | `__FILTERS__` | 上部のタグボタン群 | HTML テンプレート |
    | `__ROWS__` | 表の行(`<tr>` の並び) | HTML テンプレート |

    置換は1回で行うので、Markdown の中に `__ROWS__` などの文字列があっても、置き換えられない。

    ## タグの決まり

    | 系統 | 内容 |
    |---|---|
    | 分類 | 見出しの経路(`大分類 > 分類 > 小分類 …`)の全要素 + 自分が用語タグならその名前 + `タグ` 列に書いた見出し名(経路の全要素が加わる)・用語タグ(その用語の所属する分類と用語名が加わる)。上の階層を選ぶと、その下の行もすべて残る |
    | 特徴 | `タグ` 列に書いた特徴タグ(`features` で渡したもの。なければ特徴タグはなし) |

    表のない見出しも、タグにする(件数は `0`)。`タグ` 列には、次のいずれかだけを書く。

    | 書くもの | 使いどころ |
    |---|---|
    | 見出しの名前(`#` を除く、どの階層の見出しでもよい) | 同じ行が別の見出しの下にも属するとき。経路の上の階層も付く(例: `足し算` なら `四則演算` と `足し算`、`四則演算` なら `四則演算` だけ) |
    | 用語タグ(`#` を付けた用語の名前) | 別の分類にある用語へ関連づけるとき。その用語の所属する分類も付く |
    | 特徴タグ(`features`) | 見出しからは決まらない性質 |

    | 決まり | 内容 |
    |---|---|
    | 名前の重複 | 同じ名前を、別の見出しの下(別の大分類を含む)・特徴のタグ名・見出しと用語タグの間で重ねるとエラー |
    | 未定義のタグ | `タグ` 列に、見出し・用語タグ・特徴のどれにもない名前があるとエラー(誤字の検出) |
    | 見出しの飛ばし | `##` の次が `####` など、1つ上の階層がない見出しはエラー |
    | 用語タグの名前 | `#` の次から、最初の `<br>` または `(` の前まで。同じ名前を2行に付けるとエラー |
    | 用語タグの遡り | `タグ` 列に書いた用語タグには、その用語の分類が付く。大分類は付かない(`TERM_UP_TOP`) |
    | 表が見出しの外 | `##` より前に表があるとエラー |
    | 列の不一致 | 表の1行目が `get_column` の列名と違う、または行のセルの数が違うとエラー |

    ## 断片 HTML の書式

    断片ファイルに、差し込み指示コメント `<!-- into: 1列目の値; col: 列名; at: 位置 -->` を書くと、
    次の指示コメントまで(またはファイル末尾まで)の HTML が、指示した行のセルにネストして入る。
    1つのファイルに、指示コメントを何個でも書ける。断片は `add_element` で後から追加する(追加しなければ、何も入れ込まない)。

    | キー | 必須 | 既定値 | 内容 |
    |---|---|---|---|
    | `into` | 必須 | (なし) | 差し込み先の行の1列目(完全一致)。0件・2件以上にマッチするとエラー |
    | `col` | 任意 | 2列目(`タグ` 列を除く) | 差し込み先の列名。1列目と `タグ` 列は指定できない |
    | `at` | 任意 | `end` | セル内の位置。`end`(既存の内容の後ろ)か `start`(前) |

    | 決まり | 内容 |
    |---|---|
    | 区切り | キーは `;` で区切る(`:` の左がキー、右が値) |
    | 包み方 | 差し込む HTML は `<div class="__ID__-nested">…</div>` で包まれる(CSS が、入れ子の表の見た目を整える) |
    | 先頭の内容 | 最初の指示コメントより前には、通常のコメント以外を書けない(書き忘れの検出) |
    | 空の断片 | 指示コメントの後ろに HTML がないとエラー |
    """

    # ## ファイル名・タグ列・断片の設定
    #
    # | 定数 | 値 | 内容 |
    # |---|---|---|
    # | `CSS_SUFFIX` | `"-style.css"` | 出力する CSS のファイル名の末尾(先頭は出力 HTML の名前) |
    # | `JS_SUFFIX` | `"-script.js"` | 出力する JavaScript のファイル名の末尾 |
    # | `TAG_COL` | `"タグ"` | タグを書く列の名前。`get_column` に1つだけ含め、1列目にはしない |
    # | `FRAG_DIRECTIVE` | 正規表現 | 差し込み指示コメント(`<!-- into: … -->`) |
    # | `FRAG_AT` | `("end", "start")` | 差し込む位置(既存の内容の後ろ・前) |
    # | `CLASS_SEP` | `" > "` | 経路の表示用の区切り(エラーメッセージ用) |
    #
    # 差し込む HTML を包む `<div>` のクラス名は `self.frag_class`(`{ID}-nested`)。
    CSS_SUFFIX = "-style.css"
    JS_SUFFIX = "-script.js"
    TAG_COL = "タグ"
    FRAG_DIRECTIVE = re.compile(r"<!--\s*into\s*:(.+?)-->", re.S)
    FRAG_AT = ("end", "start")
    CLASS_SEP = " > "

    # ## 見出しと用語タグの設定
    #
    # | 定数 | 値 | 内容 |
    # |---|---|---|
    # | `HEAD` | 正規表現 | Markdown の見出し行。`#` の数に上限はない(`##` が大分類、`###` 以降が分類・小分類…) |
    # | `FENCE` | 正規表現 | コードブロックの開始・終了の行(```` ``` ```` または `~~~`)。この間は見出し・表として読まない |
    # | `SEPARATOR` | 正規表現 | 表の区切り行(`\| --- \|`)。列数が合っていなくても読み飛ばす |
    # | `TERM_MARK` | `"#"` | 1列目の先頭に付けると、その用語がタグ(用語タグ)になる印。例: `#現金出納帳` |
    # | `TERM_END` | 正規表現 | 用語タグ名の終わり。印の次から、最初の `<br>` または `(` `（` の前までが名前 |
    # | `TERM_UP_TOP` | `False` | `タグ` 列に用語タグを書いた行に、その用語の大分類も付けるか。`False` なら付けない |
    HEAD = re.compile(r"(#+)\s+(.+?)\s*$")
    FENCE = re.compile(r"\s*(```|~~~)")
    SEPARATOR = re.compile(r"\|[\s:|-]*-[\s:|-]*$")
    TERM_MARK = "#"
    TERM_END = re.compile(r"<br\s*/?>|[(（]")
    TERM_UP_TOP = False
    # ## 見出しの説明の行
    #
    # | 定数 | 内容 |
    # |---|---|
    # | `TITLE` | 見出しの `title` 属性を指定する行(`- title:説明`)にマッチする正規表現。1番目のグループが説明 |
    TITLE = re.compile(r"-\s*title\s*[:：]\s*(.*?)\s*$")

    def __init__(
        self,
        src=None,
        out=None,
        template="template/template.html",
        css_template="template/template.css",
        js_template="template/template.js",
        fragments=(),
        app_id=None,
        columns=None,
        listbox=None,
        features=(),
        feature_check=None,
        clean_ng=None,
    ):
        r"""
        ## 初期化

        相対パスは、このスクリプトのあるフォルダを基準に解決する。
        `columns` を渡さないときは、`build` の前に `get_column` を呼ぶこと。

        | 引数 | 型 | 既定値 | 説明 |
        |---|---|---|---|
        | `src` | `str` または `None` | `None` | 入力 Markdown。`None` なら、このスクリプトのあるフォルダの `.md` を自動で読み込む(`find_src`。1つだけある前提) |
        | `out` | `str` または `None` | `src` の拡張子を `.html` にしたもの | 出力 HTML |
        | `template` | `str` | `"template/template.html"` | HTML テンプレート |
        | `css_template` | `str` | `"template/template.css"` | CSS の元ファイル |
        | `js_template` | `str` | `"template/template.js"` | JavaScript の元ファイル |
        | `fragments` | `tuple[str, ...]` | `()` | 断片ファイルを最初から渡す場合に使う。後から入れるなら `add_element` を使う |
        | `app_id` | `str` または `None` | `None` | ID。`None` なら最初の `#` の見出しから決める(クラスの説明の「ID の決まり」を参照) |
        | `columns` | `list[str]` または `None` | `None` | 表の列名のリスト。渡すと `get_column` を呼ぶ |
        | `listbox` | `list[str]` または `None` | `None` | リストボックスに入れる列名のリスト。渡すと `set_listbox` を呼ぶ(`columns` も必要) |
        | `features` | `tuple[str, ...]` | `()` | `タグ` 列に書ける特徴タグ名。上部のボタン・行のタグは、この順に並ぶ |
        | `feature_check` | `dict` または `None` | `None` | 特徴タグの確認規則(`check_tags` を参照) |
        | `clean_ng` | `str` または `None` | `None` | 残っていてはいけない文字列の正規表現(`check_clean` を参照)。`None` なら確認しない |
        """
        self.here = os.path.dirname(os.path.abspath(__file__))
        self.src = self._path(src) if src else self.find_src()
        self.out = self._path(out) if out else f"{os.path.splitext(self.src)[0]}.html"
        self.template = self._read(template)
        self.css_text = self._read(css_template)
        self.js_text = self._read(js_template)
        self.fragments = [self._path(p) for p in fragments]
        self.extra = []           # `add_element` で文字列として追加された断片(`load_fragments` が読む)
        stem = os.path.splitext(os.path.basename(self.out))[0]
        out_dir = os.path.dirname(self.out)
        self.out_css = os.path.join(out_dir, stem + self.CSS_SUFFIX)
        self.out_js = os.path.join(out_dir, stem + self.JS_SUFFIX)
        self.title = self.find_title()
        self.app_id = self.make_id(app_id or self.title, os.path.splitext(os.path.basename(self.src))[0])
        self.frag_class = f"{self.app_id}-nested"
        self.groups = ("分類", "特徴")
        self.feature = tuple(features)
        self.feature_check = dict(feature_check or {})
        self.clean_ng = re.compile(clean_ng) if clean_ng else None
        self.columns, self.tag_idx, self.body_cols = [], -1, []
        self.base_cols = []       # `get_column` で渡した列名(`set_listbox` が足した列を含まない)
        self.listbox_seen = set() # 表の見出し行に実際にあったリストボックスの列名(`parse` が設定)
        self.listbox_cols = []    # リストボックスに入れる列名(`set_listbox` が設定)
        self.listbox_idx = []     # `listbox_cols` の添字(`set_listbox` が設定)
        self.rows = 0
        self.heads = []           # 見出しと用語タグの経路(表のない見出しも含む)の出現順のリスト(`parse` が設定)
        self.head_names = set()   # 見出しの名前(用語タグを除く)(`parse` が設定)
        self.titles = {}          # 見出しの名前 → `title` 属性の説明(`parse` が設定)
        self.terms = {}           # 用語タグ名 → 宣言した行番号(`parse` が設定)
        self.own = {}             # 用語タグを宣言した行の行番号 → 用語タグ名(`parse` が設定)
        self.path_of = {}         # タグ名(見出し・用語タグ) → 大分類からの経路(`class_tree` が設定)
        self.warnings = []        # 警告のリスト(`build` が設定。`save_html` が表示)
        self.nested = 0           # セルに入れ込んだ断片の数(`inject` が設定)
        self.prev = PREVIEW        # 確認用ページのひな形(ファイル先頭の `PREVIEW`)
        if columns is not None:
            self.get_column(columns)
        if listbox:
            self.set_listbox(listbox)   # `columns` がないときは、ここでエラーになる

    def _path(self, p):
        """
        ## 相対パスをスクリプト基準の絶対パスにする

        | 引数 | 型 | 説明 |
        |---|---|---|
        | `p` | `str` | パス |

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | パス | `str` | 絶対パス(絶対パスで渡されたらそのまま) |
        """
        return p if os.path.isabs(p) else os.path.join(self.here, p)

    def _read(self, p):
        """
        ## ファイルを UTF-8 で読み込む(改行コードはそのまま)

        | 引数 | 型 | 説明 |
        |---|---|---|
        | `p` | `str` | パス(相対パスはスクリプト基準) |

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | 文字列 | `str` | ファイルの内容 |
        """
        with open(self._path(p), encoding="utf-8", newline="") as f:  # 改行コードを変換しない
            return f.read()

    @staticmethod
    def _write(path, text):
        """
        ## ファイルを UTF-8 で書き出す(改行コードはそのまま)

        | 引数 | 型 | 説明 |
        |---|---|---|
        | `path` | `str` | 出力先パス |
        | `text` | `str` | 書き出す内容 |
        """
        with open(path, "w", encoding="utf-8", newline="") as f:  # 改行コードを変換しない
            f.write(text)

    def find_src(self):
        """
        ## このスクリプトのあるフォルダから、Markdown を1つ探す

        直下の `.md` だけを探す(`template/` などの中は探さない。拡張子の大文字・小文字は区別しない)。

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | パス | `str` | 見つかった `.md` の絶対パス |

        | 例外 | 条件 |
        |---|---|
        | `ValueError` | `.md` が0個、または2個以上ある(2個以上のときは、一覧を示す) |
        """
        found = sorted(f for f in os.listdir(self.here)
                       if f.lower().endswith(".md") and os.path.isfile(os.path.join(self.here, f)))
        if len(found) != 1:
            raise ValueError(
                f"{self.here} に .md が {len(found)} 個あります(1個だけにしてください): {found}"
                if found else f"{self.here} に .md がありません")
        return os.path.join(self.here, found[0])

    def add_element(self, file=None, *, into=None, html=None, col=None, at="end"):
        """
        ## 表のセルにネストして入れ込む HTML を、後から追加する

        `build` の前なら、何回でも呼べる。追加した順に入れ込む。次の2通りの使い方がある(両方は指定できない)。

        | 使い方 | 指定するもの | 内容 |
        |---|---|---|
        | 断片ファイル | `file` | 差し込み指示コメント(`<!-- into: … -->`)を書いたファイル(例: `FS.html`)。1つのファイルに何個でも書ける |
        | HTML の文字列 | `into` と `html`(`col` `at` は任意) | 指示コメントなしで、1件だけ直接入れ込む |

        | 引数 | 型 | 既定値 | 説明 |
        |---|---|---|---|
        | `file` | `str` または `None` | `None` | 断片ファイルのパス(相対パスはスクリプト基準) |
        | `into` | `str` または `None` | `None` | 差し込み先の行の1列目(完全一致) |
        | `html` | `str` または `None` | `None` | 入れ込む HTML |
        | `col` | `str` または `None` | `None` | 差し込み先の列名。`None` なら2列目(`タグ` 列を除く) |
        | `at` | `str` | `"end"` | セル内の位置。`end`(既存の内容の後ろ)か `start`(前) |

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | 自分自身 | `TableMD2HTML` | `conv.add_element(…).add_element(…)` のように続けて呼べる |

        | 例外 | 条件 |
        |---|---|
        | `ValueError` | `file` と `into`/`html` の両方、またはどちらもない。`html` が空。`at` が不正 |
        | `ValueError` | `file` のファイルがない |

        `col` の確認と、`into` にマッチする行の確認は、`build` のときに行う(列は `get_column` で決まるため)。
        """
        if (file is None) == (html is None and into is None):
            raise ValueError("add_element: file か、into と html のどちらか一方だけを指定してください")
        if file is not None:
            if into is not None or html is not None or col is not None:
                raise ValueError("add_element: file と一緒に into / html / col は指定できません")
            path = self._path(file)
            if not os.path.isfile(path):
                raise ValueError(f"add_element: ファイルがありません: {path}")
            self.fragments.append(path)
            return self
        if not into or not (html or "").strip():
            raise ValueError("add_element: into と html の両方が必要です(空にはできません)")
        if at not in self.FRAG_AT:
            raise ValueError(f"add_element: at {at!r} は使えません({', '.join(self.FRAG_AT)})")
        self.extra.append({"term": into, "col": col, "at": at, "html": html.strip(),
                           "where": f"add_element {len(self.extra) + 1}件目"})
        return self

    def get_column(self, columns):
        """
        ## Markdown の表に必要な列を設定する

        列名のリストを渡す。表の1行目(見出し行)は、このリストと一致していなければならない(`parse` が確認する)。
        `build` の前に必ず呼ぶ。

        | 位置 | 役割 |
        |---|---|
        | 1列目 | 名前の列。左に固定する。先頭に `#` を付けると用語タグになる(`mark_term`) |
        | `TAG_COL`(`タグ`)の列 | タグを書く列。表には出さず、バッジと上部のボタンになる |
        | それ以外 | 通常の列。そのまま表の列になる |

        | 引数 | 型 | 説明 |
        |---|---|---|
        | `columns` | `list[str]` | 列名のリスト。例: `["API", "引数", "戻り値", "説明", "タグ"]` |

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | 列名のリスト | `list[str]` | 設定した列名(コピー) |

        | 設定する属性 | 型 | 説明 |
        |---|---|---|
        | `self.columns` | `list[str]` | 列名のリスト |
        | `self.tag_idx` | `int` | `TAG_COL` の添字 |
        | `self.body_cols` | `list[str]` | 1列目と `TAG_COL` とリストボックスの列を除いた列名(断片を入れ込める列) |
        | `self.listbox_cols` / `self.listbox_idx` | `list` | 空にする(列が変わるため、`set_listbox` をやり直す) |

        | 例外 | 条件 |
        |---|---|
        | `ValueError` | リストでない、列が2つ未満、空の列名・重複した列名がある |
        | `ValueError` | `TAG_COL` が、ない・2つ以上ある・1列目になっている |
        """
        if not isinstance(columns, (list, tuple)) or len(columns) < 2:
            raise ValueError("get_column: 列名のリスト(2列以上)を渡してください")
        cols = [str(c).strip() for c in columns]
        if "" in cols:
            raise ValueError("get_column: 空の列名があります")
        dup = sorted({c for c in cols if cols.count(c) > 1})
        if dup:
            raise ValueError(f"get_column: 列名が重複しています: {dup}")
        if self.TAG_COL not in cols:
            raise ValueError(f"get_column: タグの列({self.TAG_COL!r})がありません: {cols}")
        if cols[0] == self.TAG_COL:
            raise ValueError(f"get_column: 1列目を {self.TAG_COL!r} にはできません(1列目は名前の列です)")
        self.columns, self.base_cols = cols, list(cols)
        self.tag_idx = cols.index(self.TAG_COL)
        self.body_cols = [c for i, c in enumerate(cols) if i not in (0, self.tag_idx)]
        self.listbox_cols, self.listbox_idx = [], []
        return list(cols)

    def set_listbox(self, columns):
        """
        ## リストボックスに入れたい列を設定する

        列名のリストを渡す。`get_column` のあと、`build` の前に呼ぶ(何回呼んでも、最後に渡したものになる)。
        渡した列は表には出さず、上部のリストボックスの項目になる(`リストボックスの決まり` を参照)。
        空のリストを渡すと、リストボックスをやめる。

        渡した列は、表ごとに、あってもなくてもよい(`parse` が確認する)。
        `get_column` にない列名を渡してもエラーにしない(表にあれば読み、どの表にもなければ `build` が警告する)。

        | 引数 | 型 | 説明 |
        |---|---|---|
        | `columns` | `list[str]` | リストボックスに入れる列名のリスト。例: `[\"リストボックス\"]` |

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | 列名のリスト | `list[str]` | 設定した列名(コピー) |

        | 設定する属性 | 型 | 説明 |
        |---|---|---|
        | `self.listbox_cols` | `list[str]` | リストボックスに入れる列名 |
        | `self.listbox_idx` | `list[int]` | `self.listbox_cols` の添字 |
        | `self.columns` | `list[str]` | `get_column` の列 + `get_column` にないリストボックスの列(末尾に足す) |
        | `self.body_cols` | `list[str]` | リストボックスの列を除いた列名にする |

        | 例外 | 条件 |
        |---|---|
        | `ValueError` | `get_column` がまだ呼ばれていない |
        | `ValueError` | リストでない、1列目・`TAG_COL` の指定、同じ列の重複 |
        """
        self._need_columns()
        if not isinstance(columns, (list, tuple)):
            raise ValueError("set_listbox: 列名のリストを渡してください")
        cols = [str(c).strip() for c in columns]
        bad = [c for c in cols if c in (self.base_cols[0], self.TAG_COL)]
        if bad:
            raise ValueError(f"set_listbox: 1列目と {self.TAG_COL!r} の列は指定できません: {bad}")
        dup = sorted({c for c in cols if cols.count(c) > 1})
        if dup:
            raise ValueError(f"set_listbox: 列名が重複しています: {dup}")
        # `get_column` にない列名は、表にあれば読む列として末尾に足す(表ごとに、あってもなくてもよい列になる)
        self.columns = self.base_cols + [c for c in cols if c not in self.base_cols]
        self.listbox_cols = cols
        self.listbox_idx = [self.columns.index(c) for c in cols]
        self.body_cols = [c for i, c in enumerate(self.columns)
                          if i not in (0, self.tag_idx, *self.listbox_idx)]
        return list(cols)

    def _need_columns(self):
        """
        ## 列が設定済みか確認する

        | 例外 | 条件 |
        |---|---|
        | `ValueError` | `get_column` がまだ呼ばれていない |
        """
        if not self.columns:
            raise ValueError("列が設定されていません。先に get_column([...]) を呼んでください")

    def find_title(self):
        """
        ## Markdown の最初の `#` の見出しを探す

        コードブロックの中は読まない。

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | 見出し | `str` | 最初の `#`(1つだけ)の見出しの文字列。なければ空文字列 |
        """
        fence = False
        with open(self.src, encoding="utf-8") as f:
            for ln in f.read().splitlines():
                if self.FENCE.match(ln):
                    fence = not fence
                    continue
                m = None if fence else self.HEAD.match(ln)
                if m and len(m.group(1)) == 1:
                    return m.group(2)
        return ""

    @staticmethod
    def make_id(text, fallback):
        """
        ## 文字列から、ID に使える文字列を作る

        | 引数 | 型 | 説明 |
        |---|---|---|
        | `text` | `str` | 元の文字列(最初の `#` の見出しなど) |
        | `fallback` | `str` | `text` から何も作れなかったときの文字列(入力ファイルの名前) |

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | ID | `str` | 英数字・`-`・`_` だけ。先頭が数字なら `p` を付ける。何も作れなければ `app` |
        """
        for s in (text, fallback):
            s = re.sub(r"[^A-Za-z0-9_-]+", "-", s or "").strip("-")
            if s:
                return s if not s[0].isdigit() else "p" + s
        return "app"

    @staticmethod
    def plain(s):
        """
        ## HTMLタグを除去した検索用の文字列を返す

        | 引数 | 型 | 説明 |
        |---|---|---|
        | `s` | `str` | HTML断片 |

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | 文字列 | `str` | タグ除去・空白正規化済み |
        """
        return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()

    @staticmethod
    def split_cells(line):
        r"""
        ## 表の1行をセルに分ける

        セル内の `\|`(エスケープした縦線)は区切りにせず、`|` に戻す。

        | 引数 | 型 | 説明 |
        |---|---|---|
        | `line` | `str` | `|` で始まり `|` で終わる1行 |

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | セルのリスト | `list[str]` | 前後の空白は除去済み |
        """
        parts = re.split(r"(?<!\\)\|", line.strip())
        return [p.strip().replace("\\|", "|") for p in parts[1:-1]]

    def parse(self):
        """
        ## Markdown を、見出しの経路つきの行データにする

        見出し(`#` の数に上限なし)で、いまの見出しの経路(大分類・分類・小分類…)を追う。
        `#`(1つ)は、プロジェクト名や説明で、経路を空にする。見出しと表以外の行(箇条書き・説明文)と、
        コードブロックの中は読み飛ばす。

        表は、空行や他の行で区切られたひとまとまりごとに、1行目を見出し行として `self.columns` と照合し、
        区切り行(`| ---`)は読み飛ばす。区切り行の列数は確認しない。
        リストボックスの列(`set_listbox`)は、表ごとにあってもなくてもよい。ない表の行は、その列を空として扱う
        (リストボックスの列を除いた列は、`get_column` と同じ並びで、すべてなければならない)。

        表のない見出しも、分類タグとして使えるよう、見出しの経路を `self.heads` に出現順で記録する。
        1列目の先頭に `#` を付けた行は、その用語の経路(見出しの経路 + 用語名)も、同じ `self.heads` に記録する(`mark_term` を参照)。

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | 行リスト | `list[tuple[int, list[str], list[str]]]` | (Markdown の行番号, 列数ぶんのセル, 経路 `[大分類]` `[大分類, 分類]` …) |

        | 設定する属性 | 型 | 説明 |
        |---|---|---|
        | `self.heads` | `list[list[str]]` | 見出しと用語タグの経路。表の有無にかかわらず、出現順に並べる。用語タグの経路は、末尾が用語名 |
        | `self.head_names` | `set[str]` | 見出しの名前(用語タグを除く) |
        | `self.titles` | `dict[str, str]` | 見出しの名前 → `- title:` で指定した説明 |
        | `self.terms` | `dict[str, int]` | 用語タグの名前 → 宣言した Markdown の行番号 |
        | `self.own` | `dict[int, str]` | 用語タグを宣言した行の、Markdown の行番号 → その用語タグの名前 |
        | `self.listbox_seen` | `set[str]` | どれかの表の見出し行にあった、リストボックスの列名(`build` が、どの表にもない列を警告するのに使う) |

        | 例外 | 条件 |
        |---|---|
        | `ValueError` | `get_column` が呼ばれていない |
        | `ValueError` | `- title:` が見出しのすぐ下にない、説明が空、同じ見出しに違う説明がある |
        | `ValueError` | `##` より前、または `#` の下に表がある |
        | `ValueError` | 1つ上の階層の見出しがない(`##` の次が `####` など) |
        | `ValueError` | 表の1行目が列名と違う(リストボックスの列の有無は除く)、または行のセルの数がその表の列の数と違う |
        """
        self._need_columns()
        rows, stack = [], []   # stack = いまの見出しの経路
        self.heads, self.head_names, self.terms, self.own = [], set(), {}, {}
        with open(self.src, encoding="utf-8") as f:
            lines = f.read().splitlines()
        fence, in_table, hdr = False, False, []
        self.listbox_seen = set()
        self.titles = {}
        head = None             # 直前の見出し(`- title:` を受け付ける間だけ設定)
        for no, ln in enumerate(lines, 1):
            if self.FENCE.match(ln):
                fence, in_table, head = not fence, False, None
                continue
            if fence:
                continue
            m = self.HEAD.match(ln)
            if m:
                in_table = False
                depth, title = len(m.group(1)), m.group(2)
                if depth == 1:
                    stack, head = [], None
                    continue
                if len(stack) < depth - 2:
                    raise ValueError(
                        f"{no}行目: 「{title}」の前に、1つ上の階層の見出し({'#' * (depth - 1)})がありません")
                stack = stack[:depth - 2] + [title]
                self.heads.append(list(stack))      # 表がなくても、見出しをタグにする
                self.head_names.add(title)
                head = title
                continue
            if not ln.strip():
                in_table = False
                continue
            t = self.TITLE.match(ln)
            if t and stack:             # `#`(プロジェクト名)の下に書いた例は、対象外
                text = t.group(1)
                if head is None or not text:
                    raise ValueError(f"{no}行目: `- title:説明` は、見出しのすぐ下に、説明を付けて1回だけ書いてください")
                if self.titles.setdefault(head, text) != text:
                    raise ValueError(f"{no}行目: 見出し「{head}」に、違う title が指定されています")
                head, in_table = None, False
                continue
            head = None
            if not ln.startswith("|"):
                in_table = False
                continue
            if not stack:
                raise ValueError(f"{no}行目: 表が大分類(##)の外にあります")
            if self.SEPARATOR.match(ln):
                continue
            cells = self.split_cells(ln)
            if not in_table:                        # 表の1行目は見出し行
                in_table = True
                hdr = [self.plain(c) for c in cells]
                core = [c for c in self.columns if c not in self.listbox_cols]
                if [c for c in hdr if c not in self.listbox_cols] != core or len(set(hdr)) != len(hdr):
                    raise ValueError(
                        f"{no}行目: 表の見出し行 {hdr} が、列 {core}(リストボックスの列 {self.listbox_cols} は、"
                        f"あってもなくてもよい)と一致しません")
                self.listbox_seen |= set(hdr) & set(self.listbox_cols)
                continue
            if len(cells) != len(hdr):
                raise ValueError(
                    f"{no}行目: セルが {len(cells)} 個です(この表の列は {len(hdr)} 個): {ln[:60]}")
            full = [cells[hdr.index(c)] if c in hdr else "" for c in self.columns]   # 表にない列は空にする
            rows.append((no, self.mark_term(no, full, stack), list(stack)))
        return rows

    def mark_term(self, no, cells, path):
        """
        ## 1列目の先頭の印(`#`)を外し、その用語をタグとして登録する

        印のない行は、何もせずそのまま返す。

        | 規則 | 内容 |
        |---|---|
        | 印 | 1列目の先頭の `TERM_MARK`(`#`) |
        | タグ名 | 印の次から、最初の `<br>` または `(` `（` の前まで(HTML タグ・前後の空白は除く) |
        | 表示 | 印だけ外して、セルの残りはそのまま使う |
        | 木での位置 | その行の見出しの経路の下(`self.heads` に `path + [名前]` を加える) |

        | 引数 | 型 | 説明 |
        |---|---|---|
        | `no` | `int` | Markdown の行番号(エラーメッセージ・`self.own` 用) |
        | `cells` | `list[str]` | 列数ぶんのセル |
        | `path` | `list[str]` | その行の見出しの経路 |

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | セルのリスト | `list[str]` | 印を外したセル(印がなければ、渡したものと同じ) |

        | 設定する属性 | 型 | 説明 |
        |---|---|---|
        | `self.terms` | `dict[str, int]` | タグ名 → 行番号を加える |
        | `self.own` | `dict[int, str]` | 行番号 → タグ名を加える |
        | `self.heads` | `list[list[str]]` | `path + [タグ名]` を加える |

        | 例外 | 条件 |
        |---|---|
        | `ValueError` | 印の後ろに用語がない、または同じタグ名が別の行にもある |
        """
        if not cells[0].startswith(self.TERM_MARK):
            return cells
        body = cells[0][len(self.TERM_MARK):].lstrip()
        name = self.plain(self.md_inline(self.TERM_END.split(body, 1)[0]))
        base = os.path.basename(self.src)
        if not name:
            raise ValueError(f"{base} {no}行目: 用語タグの印({self.TERM_MARK})の後ろに、用語がありません")
        if name in self.terms:
            raise ValueError(f"用語タグ {name!r} が、{base} {self.terms[name]}行目と {no}行目の両方にあります")
        self.terms[name], self.own[no] = no, name
        self.heads.append(path + [name])
        return [body] + cells[1:]

    def class_tree(self, all_paths):
        """
        ## 見出しと用語タグの経路から、分類の木(入れ子)を作る

        表のない見出しも木に入れる(`build` が `self.heads` を渡す)。
        用語タグは、その用語の見出しの経路の下に入る。
        同じ名前が、次のように重なっているとエラーにする。
        1件だけでも上部のボタンに出すため、件数による足切りはしない。

        | 重なり | 理由 |
        |---|---|
        | 別の見出し(別の大分類を含む)の下に、同じ名前の分類がある | 1つのタグが2か所に出て、どちらか分からなくなる |
        | 大分類と、別の見出しの下の分類が同じ名前 | 同上 |
        | 見出しと用語タグが同じ名前 | 見出しの分類なのか、用語への関連なのか、分からなくなる |
        | 特徴のタグ名と同じ | 系統をまたいで同じタグ名になる |

        同じ見出しが同じ経路で2回出てくるのは、重なりとしない。

        | 引数 | 型 | 説明 |
        |---|---|---|
        | `all_paths` | `list[list[str]]` | 見出しと用語タグの経路(`self.heads`)。出現順 |

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | 木 | `dict[str, dict]` | 名前 → その下の木(入れ子)。最上位が大分類で、末端は空の `dict`。すべて初めて出てきた順 |

        | 設定する属性 | 型 | 説明 |
        |---|---|---|
        | `self.path_of` | `dict[str, list[str]]` | タグ名(見出し・用語タグ) → 大分類からそのタグまでの経路。`tags_of` が `タグ` 列の名前を引くのに使う |

        | 例外 | 条件 |
        |---|---|
        | `ValueError` | 上の表の重なりがある |
        """
        tree, parent, path_of = {}, {}, {}
        where = lambda p: "大分類" if p is None else f"{p!r} の下"
        for path in all_paths:
            node = tree
            for i, t in enumerate(path):
                up = path[i - 1] if i else None
                if parent.setdefault(t, up) != up:
                    raise ValueError(f"分類タグ {t!r} が、{where(parent[t])} と {where(up)} の両方に使われています")
                node = node.setdefault(t, {})
                path_of.setdefault(t, path[:i + 1])
        both = sorted(set(self.terms) & self.head_names)
        if both:
            raise ValueError(f"用語タグが、見出しと同じ名前になっています: {both}")
        clash = sorted(set(path_of) & set(self.feature))
        if clash:
            raise ValueError(f"分類タグが、特徴のタグ名と重なっています: {clash}")
        self.path_of = path_of
        return tree

    def tags_of(self, no, cells, path):
        """
        ## 行のタグを系統ごとに返す

        見出しの経路に、自分自身の用語タグと、`タグ` 列(コンマ区切り)のタグを加える。`タグ` 列の名前は、次のように振り分ける。

        | `タグ` 列の名前 | 振り分け先 | 加わるタグ |
        |---|---|---|
        | 用語タグ(`self.terms` にある) | 分類 | その用語の所属する分類(大分類は `TERM_UP_TOP` が `True` のときだけ)と、用語タグ |
        | 見出しの名前(`self.path_of` にある) | 分類 | 大分類からその見出しまでの経路の全要素(再帰的に付く) |
        | `self.feature` にある名前 | 特徴 | `self.feature` の順に並べる |
        | どれでもない | (エラー) | 誤字を見つけるため |

        分類には、自分の経路にあるものを重ねない。自分自身が用語タグの行(`self.own` にある行)には、その用語タグも付く。

        | 引数 | 型 | 説明 |
        |---|---|---|
        | `no` | `int` | Markdown の行番号(エラーメッセージ・`self.own` 用) |
        | `cells` | `list[str]` | 列数ぶんのセル |
        | `path` | `list[str]` | その行の見出しの経路 |

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | タプル | `tuple[list, list]` | (分類のタグ, 特徴のタグ)。分類は経路の全要素 + 自身の用語タグ + `タグ` 列から加わるタグ |

        | 例外 | 条件 |
        |---|---|
        | `ValueError` | `タグ` 列に、見出し・用語タグ・`self.feature` のどれにもない名前がある |
        """
        names = [t.strip() for t in cells[self.tag_idx].split(",") if t.strip() not in ("", "-")]
        cls, feats = list(path), []
        add = lambda xs: cls.extend(x for x in xs if x not in cls)
        if no in self.own:
            add([self.own[no]])
        for t in dict.fromkeys(names):  # 同じ名前の重複は除く(書いた順は保つ)
            if t in self.terms:
                up = self.path_of[t][:-1]
                add((up if self.TERM_UP_TOP else up[1:]) + [t])
            elif t in self.path_of:
                add(self.path_of[t])
            elif t in self.feature:
                feats.append(t)
            else:
                feature = ", ".join(self.feature) or "なし"
                raise ValueError(
                    f"{self.plain(self.md_inline(cells[0]))}({os.path.basename(self.src)} {no}行目): "
                    f"タグ {t!r} は、見出しの名前にも、用語タグ(1列目の先頭に {self.TERM_MARK})にも、"
                    f"特徴のタグ名({feature})にもありません")
        return cls, sorted(feats, key=self.feature.index)

    def shown(self, cells):
        """
        ## 表に出す列のセルだけを取り出す

        | 引数 | 型 | 説明 |
        |---|---|---|
        | `cells` | `list[str]` | 列数ぶんのセル |

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | セルのリスト | `list[str]` | `タグ` 列とリストボックスの列を除いたセル(列の順のまま。先頭は1列目) |
        """
        return [c for i, c in enumerate(cells) if i != self.tag_idx and i not in self.listbox_idx]

    def check_clean(self, no, cells):
        """
        ## 残っていてはいけない文字列がないか確認する

        `clean_ng`(コンストラクタで渡した正規表現)がなければ、何もしない。
        `タグ` 列は対象にしない(タグ名は `tags_of` が確認する)。

        | 引数 | 型 | 説明 |
        |---|---|---|
        | `no` | `int` | Markdown の行番号(エラーメッセージ用) |
        | `cells` | `list[str]` | 列数ぶんのセル |

        | 例外 | 条件 |
        |---|---|
        | `ValueError` | `clean_ng` にマッチする文字列がある |
        """
        if not self.clean_ng:
            return
        m = self.clean_ng.search(self.plain(" ".join(self.shown(cells))))
        if m:
            raise ValueError(
                f"{self.plain(self.md_inline(cells[0]))}({os.path.basename(self.src)} {no}行目): "
                f"余分な情報 {m.group(0)!r} が残っています")

    def check_tags(self, no, cells, feats):
        """
        ## 特徴タグが、他の列の内容と食い違っていないか確認する

        `self.feature_check` にある特徴タグだけが対象。食い違っていてもエラーにはせず、警告の文字列を返す(`タグ` 列を正とするため)。

        | `feature_check` の形 | 内容 |
        |---|---|
        | キー | 特徴タグ名 |
        | 値 | `(列名のタプル, 正規表現 または None)` |
        | 正規表現が `None` | 指定した列のどれかが、`-` でも空でもなければ「内容あり」 |
        | 正規表現がある | 指定した列の文字列(HTML タグ除去済み)に、正規表現がマッチすれば「内容あり」 |

        | 引数 | 型 | 説明 |
        |---|---|---|
        | `no` | `int` | Markdown の行番号(警告用) |
        | `cells` | `list[str]` | 列数ぶんのセル |
        | `feats` | `list[str]` | `tags_of` が返した、その行の特徴タグ |

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | 警告のリスト | `list[str]` | 食い違いごとに1件。なければ空リスト |
        """
        warns = []
        for tag, (cols, rx) in self.feature_check.items():
            vals = [cells[self.columns.index(c)] for c in cols]
            if rx is None:
                expect = any(v not in ("-", "") for v in vals)
            else:
                expect = bool(re.search(rx, self.plain(" ".join(vals))))
            if expect != (tag in feats):
                warns.append(
                    f"{self.plain(self.md_inline(cells[0]))}({os.path.basename(self.src)} {no}行目): "
                    + (f"{tag!r} の内容があるのに、タグ列にありません" if expect
                       else f"タグ列に {tag!r} がありますが、内容がありません"))
        return warns

    @staticmethod
    def md_inline(s):
        r"""
        ## セル内の Markdown を HTML にする

        | 書き方 | 変換後 | 補足 |
        |---|---|---|
        | `` `x` `` | `<code>x</code>` | 中身は HTML エスケープする。中の `**` は強調にしない |
        | `**x**` | `<strong>x</strong>` | バッククォートの外だけ |

        | 引数 | 型 | 説明 |
        |---|---|---|
        | `s` | `str` | セルの内容 |

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | HTML | `str` | 変換後の文字列 |
        """
        bold = lambda t: re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
        parts = re.split(r"(`[^`\n]+`)", s)
        return "".join(
            f"<code>{html.escape(p[1:-1], quote=False)}</code>" if i % 2 else bold(p)
            for i, p in enumerate(parts))

    def load_fragments(self):
        """
        ## 断片ファイルを、差し込み指示コメントごとに分ける

        `self.fragments` のファイルを順に読み、`<!-- into: … -->` ごとに、次の指示コメントまでの HTML を1件にする。
        そのあとに、`add_element` で文字列として追加された断片(`self.extra`)を、追加した順に加える。

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | 断片のリスト | `list[dict]` | ファイルの順・書いた順。空なら空リスト |

        | 戻り値の要素のキー | 型 | 説明 |
        |---|---|---|
        | `term` | `str` | 差し込み先の1列目の値 |
        | `col` | `str` | 差し込み先の列名(`self.body_cols` のどれか) |
        | `at` | `str` | 位置(`end` `start`) |
        | `html` | `str` | 差し込む HTML(前後の空白は除去済み) |
        | `where` | `str` | `ファイル名 N行目`(エラーメッセージ用) |

        | 例外 | 条件 |
        |---|---|
        | `ValueError` | 最初の指示コメントより前に、コメント以外の内容がある |
        | `ValueError` | 指示コメントに、`into` の値がない・未知のキー・`col` や `at` の値が不正 |
        | `ValueError` | 指示コメントの後ろに HTML がない |
        | `ValueError` | `add_element` で渡した `col` が、使えない列名 |
        """
        frags = []
        for p in self.fragments:
            text, name = self._read(p), os.path.basename(p)
            marks = list(self.FRAG_DIRECTIVE.finditer(text))
            head = text[:marks[0].start()] if marks else text
            if re.sub(r"<!--.*?-->", "", head, flags=re.S).strip():
                raise ValueError(f"{name}: 最初の指示コメント(<!-- into: … -->)より前に、内容があります")
            for i, m in enumerate(marks):
                where = f"{name} {text.count(chr(10), 0, m.start()) + 1}行目"
                parts = [s.strip() for s in m.group(1).split(";")]
                opt = {"col": self.body_cols[0] if self.body_cols else "", "at": "end"}
                for s in parts[1:]:
                    k, sep, v = s.partition(":")
                    if not sep or k.strip() not in opt:
                        raise ValueError(f"{where}: 指示 {s!r} が分かりません(使えるキー: col, at)")
                    opt[k.strip()] = v.strip()
                if not parts[0]:
                    raise ValueError(f"{where}: into の値がありません")
                if opt["col"] not in self.body_cols:
                    raise ValueError(f"{where}: col {opt['col']!r} は使えません({', '.join(self.body_cols)})")
                if opt["at"] not in self.FRAG_AT:
                    raise ValueError(f"{where}: at {opt['at']!r} は使えません({', '.join(self.FRAG_AT)})")
                end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
                body = text[m.end():end].strip()
                if not body:
                    raise ValueError(f"{where}: 指示コメントの後ろに HTML がありません")
                frags.append({"term": parts[0], "col": opt["col"], "at": opt["at"], "html": body, "where": where})
        for e in self.extra:
            col = e["col"] or (self.body_cols[0] if self.body_cols else "")
            if col not in self.body_cols:
                raise ValueError(f"{e['where']}: col {col!r} は使えません({', '.join(self.body_cols)})")
            frags.append({**e, "col": col})
        return frags

    def inject(self, rows):
        """
        ## 断片を、指示された行・列のセルにネストして入れ込む

        1列目(`**…**`・`` `…` `` と HTML タグを除いたもの)が、断片の `term` と完全一致する行を探す。
        元のセルが `-` または空なら、断片だけにする。`rows` 自体は書き換えない(コピーを返す)。

        | 引数 | 型 | 説明 |
        |---|---|---|
        | `rows` | `list[tuple[int, list[str], list[str]]]` | `parse` の結果 |

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | 行リスト | `list[tuple[int, list[str], list[str]]]` | `rows` と同じ形。指示された行のセルだけ断片入り |

        | 設定する属性 | 型 | 説明 |
        |---|---|---|
        | `self.nested` | `int` | 入れ込んだ断片の数 |

        | 例外 | 条件 |
        |---|---|
        | `ValueError` | 断片の `term` にマッチする行が、0件または2件以上(誤字・曖昧さの検出) |
        """
        out = [(no, list(c), p) for no, c, p in rows]
        frags = self.load_fragments()
        for f in frags:
            hit = [r for r in out if self.plain(self.md_inline(r[1][0])) == f["term"]]
            if len(hit) != 1:
                raise ValueError(
                    f"{f['where']}: {f['term']!r} にマッチする行が {len(hit)} 件あります(1件だけにしてください)")
            cells, i = hit[0][1], self.columns.index(f["col"])
            box = f'<div class="{self.frag_class}">{f["html"]}</div>'
            if cells[i] in ("-", ""):
                cells[i] = box
            else:
                cells[i] = cells[i] + "\n" + box if f["at"] == "end" else box + "\n" + cells[i]
        self.nested = len(frags)
        return out

    def listbox_of(self, no, cells):
        """
        ## 行のセルから、リストボックスに入れる項目を取り出す

        `set_listbox` で渡した列のセルを、列の順に見る。セルが `-` または空なら、その列では何も追加しない。

        | 引数 | 型 | 説明 |
        |---|---|---|
        | `no` | `int` | Markdown の行番号(エラーメッセージ用) |
        | `cells` | `list[str]` | 列数ぶんのセル |

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | 項目のリスト | `list[str]` | 表示用の文字列(`` `…` ``・`**…**` を外したもの)。同じ文字列は1つにまとめる。なければ空リスト |

        | 例外 | 条件 |
        |---|---|
        | `ValueError` | 項目が、見出し・用語タグ・特徴のタグ名と同じ、または `|` を含む |
        """
        items = []
        for i in self.listbox_idx:
            text = self.plain(self.md_inline(cells[i]))
            if text in ("", "-"):
                continue
            if "|" in text or text in self.path_of or text in self.terms or text in self.feature:
                raise ValueError(
                    f"{self.plain(self.md_inline(cells[0]))}({os.path.basename(self.src)} {no}行目): "
                    f"列 {self.columns[i]!r} の {text!r} は、リストボックスの項目にできません"
                    f"(見出し・用語タグ・特徴のタグ名と同じ、または | を含む)")
            if text not in items:
                items.append(text)
        return items

    def listbox_html(self, items):
        """
        ## 上部のリストボックス(`<select>`)を作る

        | 引数 | 型 | 説明 |
        |---|---|---|
        | `items` | `list[list[str]]` | 行ごとの項目(`listbox_of` の結果を行の順に並べたもの) |

        | `<option>` | 内容 |
        |---|---|
        | 先頭 | 「指定なし」(`value` は空。選ぶと絞り込みを解除する) |
        | それ以降 | 項目の文字列(`value` も同じ。JavaScript が、これをタグ名として使う)。最初に出てきた順で、重複なし |

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | HTML | `str` | `<select>` を含むブロック。項目が1つもなければ空文字列 |
        """
        names = list(dict.fromkeys(x for row in items for x in row))
        if not names:
            return ""
        esc = html.escape
        opts = "\n".join(f'                <option value="{esc(n)}">{esc(n)}</option>' for n in names)
        sid = f"{self.app_id}-listbox"
        return (
            f"""\
<div class="pt-3 d-flex flex-wrap gap-2 align-items-center mb-1">
            <label for="{sid}" class="me-1">{esc("・".join(self.listbox_cols))}</label>
            <select id="{sid}" class="form-select form-select-sm w-auto">
                <option value="">指定なし</option>
{opts}
            </select>
        </div>
        """
        )

    def title_attr(self, name):
        """
        ## 分類タグの `title` 属性を作る

        | 引数 | 型 | 説明 |
        |---|---|---|
        | `name` | `str` | タグ名 |

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | 属性 | `str` | ` title="説明"`(先頭に空白)。説明のないタグは空文字列 |
        """
        text = self.titles.get(name)
        return f' title="{html.escape(text)}"' if text else ""

    def row_html(self, cells, tags, extra=()):
        """
        ## 1行分の `<tr>` を作る

        | 引数 | 型 | 既定値 | 説明 |
        |---|---|---|---|
        | `cells` | `list[str]` | (なし) | 列数ぶんのセル(`タグ` 列は `tags` に反映済みなので使わない) |
        | `tags` | `list[str]` | (なし) | この行のタグ(分類+特徴)。バッジになり、`data-tags` にも入る |
        | `extra` | `list[str]` | `()` | バッジにしないタグ(リストボックスの項目)。`data-tags` にだけ入る |

        | バッジの色 | 対象 |
        |---|---|
        | `text-bg-success`(緑) | 用語タグ(`self.terms` にある名前) |
        | `text-bg-secondary`(灰) | それ以外(見出しの分類・特徴) |

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | HTML | `str` | `<tr>…</tr>` |
        """
        esc = html.escape
        fix = lambda s: s if s not in ("-", "") else '<span class="text-body-tertiary">—</span>'
        cell = lambda s: f"<td>{fix(self.md_inline(s))}</td>"
        shown = self.shown(cells)
        badges = "".join(
            f'<button type="button" class="tag badge text-bg-{"success" if t in self.terms else "secondary"}" data-tag="{esc(t)}"{self.title_attr(t)}>{esc(t)}</button>'
            for t in tags)
        tds = "\n                    ".join(cell(c) for c in shown[1:])
        return (
            f"""\
                <tr data-tags="{esc("|".join([*tags, *extra]))}">
                    <th scope="row" class="name">{self.md_inline(shown[0])}<div class="tags">{badges}</div></th>
                    {tds}
                </tr>"""
        )

    def group(self, title, names, count):
        """
        ## 上部のタグボタン群(1系統分)を作る

        | 引数 | 型 | 説明 |
        |---|---|---|
        | `title` | `str` | 系統名(特徴) |
        | `names` | `list[str]` | タグ名の候補(表示順) |
        | `count` | `dict[str, int]` | タグ名 → 該当件数 |

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | HTML | `str` | ボタンの並び。該当が1件もないタグは出さない。表示するタグがなければ空文字列 |
        """
        esc = html.escape
        btns = "".join(
            f"""\
<button type="button" class="btn btn-sm btn-outline-primary" data-tag="{esc(n)}">
                    {esc(n)} 
                    <span class="badge text-bg-light">{count[n]}</span>
                </button>
                """
            for n in names if count.get(n, 0) >= 1)
        if not btns:
            return ""
        return (
            f"""\
<div class="pt-3 d-flex flex-wrap gap-1 align-items-center mb-1">
            <div class="me-1">{title}</div>
            <div>
                {btns}
            </div>
        </div>
        """
        )

    def class_group(self, title, tree, count):
        """
        ## 上部の分類ボタン群を、木の形(入れ子・インデント)にして作る

        系統名を1行目に置き、その下に大分類ごとのブロック(`pb-4`)を縦に並べる。
        ブロックの中は、1行目が大分類のボタン(太字)、その下に、1段(`ps-3`)ずつ字下げして、下の階層を並べる。
        子が続けて末端(下の階層がない)のときは、横に並べて1行にする。下の階層があるものは、そのボタンの下に字下げして続ける。
        大分類・分類を選ぶと、その下の行もすべて残る(経路の全要素がタグのため)。

        | ボタンの色 | 対象 |
        |---|---|
        | `btn-outline-primary`(青) | 見出しの分類 |
        | `btn-outline-success`(緑) | 用語タグ(`self.terms` にある名前)。行のバッジと同じ色 |

        | 引数 | 型 | 説明 |
        |---|---|---|
        | `title` | `str` | 系統名(分類) |
        | `tree` | `dict[str, dict]` | 分類の木(`class_tree` の結果) |
        | `count` | `dict[str, int]` | タグ名 → 該当件数(表のない見出しで、どの行も使っていないタグは `0` 件として表示する) |

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | HTML | `str` | 系統名 + 大分類ごとのブロック。木が空なら空文字列 |
        """
        esc = html.escape

        def btn(t, top=False):
            kind = "success" if t in self.terms else "primary"
            return (
                f'<button type="button" class="btn btn-sm btn-outline-{kind}{" fw-bold" if top else ""}" data-tag="{esc(t)}"{self.title_attr(t)}>'
                f'{esc(t)} <span class="badge text-bg-light">{count.get(t, 0)}</span></button>'
            )

        def line(btns):
            return f'<div class="d-flex flex-wrap gap-1 pb-1">{" ".join(btns)}</div>'

        def children(sub):
            out, leaves = [], []
            for t, s in sub.items():
                if not s:                      # 末端は、続くものと1行にまとめる
                    leaves.append(btn(t))
                    continue
                if leaves:
                    out.append(line(leaves))
                    leaves = []
                out.append(f'<div>{btn(t)}\n{children(s)}</div>')
            if leaves:
                out.append(line(leaves))
            return f'<div class="ps-3 pt-1">{"".join(out)}</div>' if out else ""

        blocks = "".join(
            f"""\
                <div class="pb-4">
                    {btn(top, True)}
                    {children(sub)}
                </div>
"""
            for top, sub in tree.items())
        if not blocks:
            return ""
        return (
            f"""\
<div class="pt-3">
            <div class="me-1">{title}</div>
            <div>
                {blocks.strip()}
            </div>
        </div>
        """
        )

    def fill(self, text, values=None):
        """
        ## テンプレートのプレースホルダを、1回の置換でまとめて置き換える

        1回で置き換えるので、置換後の文字列(Markdown の内容など)に `__ROWS__` などがあっても、置き換えない。

        | 引数 | 型 | 説明 |
        |---|---|---|
        | `text` | `str` | テンプレート |
        | `values` | `dict[str, str]` または `None` | プレースホルダ名(`__` なし) → 置換先。`ID` は常に `self.app_id` |

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | 文字列 | `str` | 置換後。`values` にない `__XXX__` はそのまま残す |
        """
        vals = {"ID": self.app_id, **(values or {})}
        return re.sub(r"__([A-Z]+)__", lambda m: vals.get(m.group(1), m.group(0)), text)

    def build(self):
        """
        ## HTML 全体を組み立てる

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | HTML | `str` | テンプレートのプレースホルダを置換したもの(改行は CRLF にそろえる) |

        テンプレートの `__TITLE__` は、最初の `#` の見出し(なければ ID)に置き換える。
        行数は `self.rows` に、タグごとの件数は `self.count` に、分類の木(入れ子)は `self.tree` に、
        警告は `self.warnings` に入る。
        """
        rows = self.parse()
        tree = self.class_tree(self.heads)  # 表のない見出し・用語タグもタグにする
        tags, boxes, self.warnings = [], [], []
        self.warnings += [f"リストボックスの列 {c!r} は、どの表にもありません(列名の誤字では?)"
                          for c in self.listbox_cols if c not in self.listbox_seen]
        for no, c, path in rows:
            self.check_clean(no, c)
            cat, feat = self.tags_of(no, c, path)
            self.warnings += self.check_tags(no, c, feat)
            tags.append(cat + feat)
            boxes.append(self.listbox_of(no, c))    # `-` と空は入らない
        count = {}
        for ts in tags:
            for t in ts:
                count[t] = count.get(t, 0) + 1
        rows = self.inject(rows)  # 検査のあとで入れ込む(断片は検査の対象外)
        body = [self.row_html(c, ts, bx) for (_, c, _), ts, bx in zip(rows, tags, boxes)]
        self.rows, self.count, self.tree = len(body), count, tree
        filters = (
            self.class_group(self.groups[0], tree, count)
            + self.group(self.groups[1], list(self.feature), count)
        )
        shown = self.shown(self.columns)
        out = self.fill(self.template, {
            "TITLE": html.escape(self.title or self.app_id),
            "NAME": html.escape(shown[0]),
            "HEAD": "".join(f"<th>{html.escape(c)}</th>" for c in shown[1:]),
            "LISTBOX": self.listbox_html(boxes),
            "FILTERS": filters,
            "ROWS": "\n".join(body),
        })
        return re.sub(r"\r?\n", "\r\n", out)

    def save_html(self):
        """
        ## HTML の断片を `self.out` に書き出す

        `build` が集めた警告(`check_tags`)があれば、標準エラーに `WARN` 付きで表示する。

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | パス | `str` | 書き出したファイルのパス |
        """
        out = self.build()
        self._write(self.out, out)
        print(self.rows, "rows,", self.nested, "nested,", len(out), "bytes ->", self.out)
        for w in self.warnings:
            print("WARN", w, file=sys.stderr)
        return self.out

    def save_css(self):
        """
        ## CSS を `self.out_css` に書き出す(`__ID__` は ID に置き換える)

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | パス | `str` | 書き出したファイルのパス |
        """
        self._write(self.out_css, self.fill(self.css_text))
        print("css ->", self.out_css)
        return self.out_css

    def save_js(self):
        """
        ## JavaScript を `self.out_js` に書き出す(`__ID__` は ID に置き換える)

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | パス | `str` | 書き出したファイルのパス |
        """
        self._write(self.out_js, self.fill(self.js_text))
        print("js ->", self.out_js)
        return self.out_js

    def save(self):
        """
        ## HTML・CSS・JavaScript の3ファイルをまとめて書き出す

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | パスのリスト | `list[str]` | HTML・CSS・JavaScript の順 |
        """
        return [self.save_html(), self.save_css(), self.save_js()]

    def save_preview(self):
        """
        ## 確認用ページ(Bootstrap CDN + CSS + JS + MathJax CDN 込み)を書き出す

        貼り付け先のページがなくても、ブラウザで開くだけで動作を確認できる。
        `self.out` の拡張子の前に `-preview` を付けたファイルに書き出す。

        | 戻り値 | 型 | 説明 |
        |---|---|---|
        | パス | `str` | 書き出したファイルのパス |
        """
        path = f"""{os.path.splitext(self.out)[0]}-preview.html"""
        body = self.build()
        page = self.prev.replace("__FRAGMENT__", "\0")
        page = self.fill(page, {
            "TITLE": html.escape(self.title or self.app_id),
            "CSS": os.path.basename(self.out_css),
            "JS": os.path.basename(self.out_js),
        })
        with open(path, "w", encoding="utf-8") as f:
            f.write(page.replace("\0", body))
        print("preview ->", path)
        return path


if __name__ == "__main__":
    conv = TableMD2HTML()      # このフォルダの .md を自動で読み込む(1つだけある前提)
    conv.get_column(["API", "引数", "戻り値", "説明", "タグ", "リストボックス"])
    conv.set_listbox(["リストボックス"])                            # この列は表に出さず、上部のリストボックスにする(`-`・空は追加しない)
    # conv.add_element("FS.html")                                   # 断片ファイルの後付け(指示コメント付き)
    # conv.add_element(into="penapi_add(a, b)", html="<table>…</table>", col="説明")   # HTML の直接指定
    conv.save()

    if "y" in input("プレビュー？[y/n] : "):
        conv.save_preview()
