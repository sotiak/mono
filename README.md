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

Nattoは、Noto Sans Monoの欧文とBIZ UDゴシックの和文を組み合わせた別ファミリーです。欧文の字形と送り幅はNoto Sans Monoのまま使い、可変ウェイトだけを和文の画線に合わせて調整しています。Regular / Boldのみで、イタリック・合字・Texture Healingはありません（可視全角スペースとNerd Fontsは共通設定に従います）。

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

`config.toml`でフォントビルド時のパラメータを設定できます。`[sotiak]`はSotiakのセル幅、欧文の高さ倍率、縦画のウェイト補正、`[sotiak.japanese]`はM PLUS 1の倍率とウェイトを持ちます。`[japanese]`と`[natto]`はNatto用です。

### Release publishing

Sotiak Monoは`pyproject.toml`の`project.version`を繰り上げて`v*`タグを、Nattoは`config.toml`の`[natto].version`を繰り上げて`natto-v*`タグをpushします。 

## ライセンス

SIL Open Font License 1.1。Iosevka、M PLUS 1、BIZ UDゴシック、Nerd Fonts、0xProto、JetBrains Monoの帰属表示は[assets/licenses](assets/licenses)にあります。
