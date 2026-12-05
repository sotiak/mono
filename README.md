# Sotiak Mono

Sotiak Monoは、Iosevkaの欧文に0xProtoの字形（v/V/w/W/A/e/c/s）を一部取り入れ、和文にM PLUS 1を組み合わせた、Nerd Fonts対応のプログラミング用フォントです。記号の一部はBIZ UDゴシックで補完しています。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/images/specimen-hero-dark.png">
  <img src=".github/images/specimen-hero-light.png" alt="Sotiak Monoの見出し" width="880">
</picture>

## Showcase

[書体見本サイト](https://sotiak.github.io/mono/) / [HTMLソース](site/index.html)。Iosevka SS03 / JetBrains Mono / Consolasとの比較、字形の設計、代表文字を掲載しています。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/images/specimen-design-dark.png">
  <img src=".github/images/specimen-design-light.png" alt="ftijの字形とx-height、r・j・h/nの輪郭（細い青い線は元の字形）" width="880">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset=".github/images/specimen-features-dark.png">
  <img src=".github/images/specimen-features-light.png" alt="calt・ss01・ss19・ss20の有効・無効比較" width="880">
</picture>

## Natto

Nattoは、Noto Sans Monoの欧文とM PLUS 1の和文を組み合わせた別ファミリーです。立体はNoto Sans Monoの字形と送り幅を使い、合字に関わる演算子（= - + < > / \ *）は0xProtoと同じ軸に中心を揃えています。イタリックは欧文・和文とも同じ角度（10°）で機械的に傾けた合成イタリックです。和文は可変ウェイトで欧文の画線に合わせ、M PLUS 1にない文字はBIZ UDゴシックで補完します。Regular / Bold / Italic / Bold Italicの4スタイルで、0xProtoと同じ字形を崩さない合字（ss19。既定ではオフ）とTexture Healing（calt）を備えます（可視全角スペースとNerd Fontsは共通設定に従います）。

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

`config.toml`でフォントビルド時のパラメータを設定できます。`[sotiak]`はSotiakのセル幅、欧文の高さ倍率、縦画のウェイト補正、`[sotiak.japanese]`はM PLUS 1の倍率とウェイトを持ちます。`[japanese]`はNattoのM PLUS 1の倍率・ウェイト、`[natto]`はNoto Sans Monoのウェイトとイタリックの傾きを持ちます。

### Release publishing

Sotiak Monoは`pyproject.toml`の`project.version`を繰り上げて`v*`タグを、Nattoは`config.toml`の`[natto].version`を繰り上げて`natto-v*`タグをpushします。 

## ライセンス

SIL Open Font License 1.1。Iosevka、M PLUS 1、BIZ UDゴシック、Noto Sans Mono、Nerd Fonts、0xProto、JetBrains Monoの帰属表示は[assets/licenses](assets/licenses)にあります。
