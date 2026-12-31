# Kuragari player

The video player of [Kuragari](https://github.com/everybodydies/kuragari)'s iPhone app. It is [MPVUI](https://github.com/LePips/MPVUI) 0.14.0 by Ethan Pippin with newer libraries, for the time until MPVUI has them itself. Everything below is about MPVUI. Its licences apply here unchanged: see [LICENSE](LICENSE) and [Build/RECIPE_LICENSE](Build/RECIPE_LICENSE).

# MPVUI

A Swift video player for SwiftUI and [Android](Android/README.md) Compose, backed by mpv.

## Usage

```swift
import MPVUI
import SwiftUI

struct MyVideoPlayer: View {

    @State
    private var player = MPVPlayer()

    let url: URL

    var body: some View {
        MPVVideoPlayer(player: player)
            .task(id: url) { player.load(url) }
    }
}
```

## Development

- [Architecture](Documentation/ARCHITECTURE.md): shared core, platform integration, and build diagrams.
- [Building](Build/BUILD.md): native libraries, local artifact selection, and release candidates.
- [Patches](Build/PATCHES.md): native changes and their purposes.
- [Rendering](Build/RENDERING.md): video output, high dynamic range, and subtitles.
- [Testing](Documentation/TESTING.md): shared core, platform integration, and consumer checks.
