# Sotiak Mono

Sotiak Monoは、Recursive Mono Linearの欧文とM PLUS 3の和文を組み合わせた、Nerd Fonts対応のプログラミング用フォントです。Recursiveの`MONO=1`・`CASL=0`（Mono Linear）を固定し、Light / Regular / Medium / SemiBold / Boldの5ウェイトと、それぞれのイタリック（9°）の計10スタイルを持ちます。和文はM PLUS 3を段ごとにウェイト調整して1.15倍で組み、イタリックは9°傾けます。Recursiveのstylistic sets（ss01–ss12、ss20）を継承し、0xProto方式の記号の形を保つ合字（`dlig`、既定オフ）とTexture Healingを追加しています。可視全角スペースはss19、Nerd Fontsは共通設定に従います。和文の収録はM PLUS 3に従い、JIS X 0208は6,879字中5,614字です（第2水準漢字1,124字と一部の記号・ギリシャ文字・キリル文字が欠落）。M PLUS 3は半角カナを含みません。

![Sotiak Monoのウェイトとイタリック](.github/images/specimen-hero-light.png)

![Sotiak Monoのコード表示](.github/images/specimen-code-light.png)

## Natto

Nattoは、Noto Sans Monoの欧文とNoto Sans JPの和文を組み合わせた別ファミリーです。立体はNoto Sans Monoの字形と送り幅を使い、合字に関わる演算子（= - + < > / \ *）は0xProtoと同じ軸に中心を揃えています。イタリックは欧文・和文とも同じ角度（10°）で機械的に傾けた合成イタリックです。和文は可変ウェイトで欧文の画線に合わせます。Regular / Bold / Italic / Bold Italicの4スタイルで、0xProtoと同じ字形を崩さない合字（ss19。既定ではオフ）とTexture Healing（calt）を備えます（可視全角スペースとNerd Fontsは共通設定に従います）。

- ビルド: `uv run build-natto`
- 出力: `dist/Natto-*.ttf`
- リリース: `config.toml`の`[natto].version`を上げて`natto-v*`タグをpush

## Development

- Runtime, system library: Nix
- Python dependencies: uv

### Setup

```sh
direnv allow   # or run; nix develop
uv sync
```

### Build / Test

```sh
uv run build
uv run build-natto
uv run pytest
fontspector --configuration fontbakery.toml dist/SotiakMono-*.ttf
fontspector --configuration natto-fontbakery.toml dist/Natto-*.ttf
```

### Build configuration

`config.toml`でフォントビルド時のパラメータを設定できます。`[sotiak]`はSotiak Monoのイタリック角度、`[sotiak.japanese]`はM PLUS 3の倍率を持ちます。`[japanese]`はNattoのNoto Sans JPの倍率・ウェイト、`[natto]`はNoto Sans Monoのウェイトとイタリックの傾きを持ちます。

### Release publishing

Sotiak Monoは`pyproject.toml`の`project.version`を繰り上げて`v*`タグを、Nattoは`config.toml`の`[natto].version`を繰り上げて`natto-v*`タグを、

## ライセンス

SIL Open Font License 1.1。Recursive、M PLUS 3、Noto Sans JP、Noto Sans Mono、Nerd Fontsの帰属表示は[assets/licenses](assets/licenses)にあります。
