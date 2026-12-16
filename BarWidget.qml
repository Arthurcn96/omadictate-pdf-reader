import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui

BarWidget {
  id: root
  moduleName: "neotech3000.omadictate-pdf-reader"

  readonly property string homeDir: Quickshell.env("HOME") || ""
  readonly property color popupText: Commons.Color.popups.text
  readonly property color accentColor: Commons.Color.accent

  property bool popupOpen: false
  property string pendingCommand: ""
  property bool hasDoc: false
  property string bookTitle: ""
  property string docPath: ""
  property color highlightColor: "#FFD166"
  property bool barTicker: true
  property int pageNumber: 0
  property int pageTotal: 0
  property bool reading: false
  property bool paused: false
  property string status: "empty"
  property string errorText: ""
  property var lines: [[], [], [], [], []]
  property bool bridgeFailed: false
  property bool pendingOpenApp: false

  readonly property real tickerWidth: Style.space(200)
  readonly property real tickerHalf: tickerWidth / 2
  readonly property real tickerGap: Style.space(5)

  // Measure words with the real bar font so the strip can be built from
  // pixel widths instead of a fixed word count.
  readonly property var tickerMetricsModel: {
    var source = root.lines || []
    var list = []
    for (var i = 0; i < source.length; i++) {
      var line = source[i] || []
      for (var j = 0; j < line.length; j++) {
        var t = String(line[j][0])
        if (t !== "") list.push(t)
      }
    }
    return list
  }

  readonly property string tickerMeasureKey: tickerMetricsModel.join("\n") + "|" + (root.bar ? String(root.bar.fontFamily) : "")
  property var tickerMetrics: ({})
  property string tickerLayoutKey: ""

  function refreshTickerMetrics() {
    var words = root.tickerMetricsModel
    var measure = tickerMeasure
    var out = {}
    for (var i = 0; i < words.length; i++) {
      var w = String(words[i])
      out[w] = measure.widthFor(w)
    }
    root.tickerMetrics = out
    root.rebuildTickerLayout()
  }

  function rebuildTickerLayout() {
    var source = root.lines || []
    var tokens = []
    var active = -1
    for (var i = 0; i < source.length; i++) {
      var line = source[i] || []
      for (var j = 0; j < line.length; j++) {
        tokens.push({ text: String(line[j][0]), active: line[j][1] === true })
        if (line[j][1] === true) active = tokens.length - 1
      }
    }
    if (!root.reading || !root.barTicker || active < 0 || tokens[active].text === "") {
      root.tickerLayout = { ok: false, active: 0, activeWord: "", activeWidth: 0, tokens: [], offsets: {} }
      return
    }
    var metrics = root.tickerMetrics
    var word = tokens[active].text
    var activeWidth = metrics[word] !== undefined ? metrics[word] : tickerMeasure.widthFor(word)
    var offsets = {}
    offsets[String(active)] = -activeWidth / 2
    // Walk left and right from the active word, keeping every word whose
    // box fits inside the fixed strip; the active word stays centered and
    // the surrounding text keeps its true width, so nothing stretches.
    var edge = -activeWidth / 2
    for (var k = active - 1; k >= 0; k--) {
      var w = tokens[k].text
      if (w === "") continue
      var width = metrics[w] !== undefined ? metrics[w] : tickerMeasure.widthFor(w)
      var left = edge - root.tickerGap - width
      if (left < -root.tickerHalf) break
      offsets[String(k)] = left
      edge = left
    }
    edge = activeWidth / 2
    for (var m = active + 1; m < tokens.length; m++) {
      var w2 = tokens[m].text
      if (w2 === "") continue
      var width2 = metrics[w2] !== undefined ? metrics[w2] : tickerMeasure.widthFor(w2)
      var left2 = edge + root.tickerGap
      if (left2 + width2 > root.tickerHalf) break
      offsets[String(m)] = left2
      edge = left2 + width2
    }
    root.tickerLayout = {
      ok: true,
      active: active,
      activeWord: word,
      activeWidth: activeWidth,
      tokens: tokens,
      offsets: offsets,
    }
  }

  property var tickerLayout: ({ ok: false, active: 0, activeWord: "", activeWidth: 0, tokens: [], offsets: {} })

  onLinesChanged: rebuildTickerLayout()
  onReadingChanged: rebuildTickerLayout()
  onBarTickerChanged: rebuildTickerLayout()
  onTickerMeasureKeyChanged: refreshTickerMetrics()
  Component.onCompleted: refreshTickerMetrics()

  readonly property bool showTicker: tickerLayout.ok
  readonly property bool hasTicker: showTicker

  implicitWidth: hasTicker ? iconButton.implicitWidth + Style.space(6) + tickerWidth : iconButton.implicitWidth
  implicitHeight: barSize

  readonly property bool hasLines: {
    var source = root.lines || []
    for (var i = 0; i < source.length; i++)
      if (source[i] && source[i].length > 0) return true
    return false
  }

  readonly property string statusLabel: {
    switch (root.status) {
      case "loading": return strings.t("loading")
      case "analyzing": return strings.t("analyzing")
      case "reading": return strings.t("reading")
      case "paused": return strings.t("paused")
      case "ready": return strings.t("ready")
      case "error": return strings.t("error")
      default: return strings.t("empty")
    }
  }

  readonly property string subtitleText: {
    if (root.bridgeFailed || root.status === "error") return strings.t("error")
    if (!root.hasDoc) return strings.t("empty")
    return strings.t("pageStatus").arg(root.pageNumber).arg(root.pageTotal).arg(root.statusLabel)
  }

  Translations { id: strings; directory: Qt.resolvedUrl("i18n") }

  function applyView(view) {
    root.bridgeFailed = false
    root.hasDoc = view.hasDoc === true
    root.bookTitle = String(view.title || "")
    root.docPath = String(view.path || "")
    root.highlightColor = String(view.highlightColor || "#FFD166")
    root.barTicker = view.barTicker !== false
    root.pageNumber = Number(view.page || 0)
    root.pageTotal = Number(view.total || 0)
    root.reading = view.reading === true
    root.paused = view.paused === true
    root.status = String(view.status || "empty")
    root.errorText = String(view.error || "")
    root.lines = Array.isArray(view.lines) ? view.lines : [[], [], [], [], []]
    root.maybeQuitBridge()
  }

  function postCommand(command) {
    if (!bridge.running) {
      root.pendingCommand = command
      bridge.running = true
      return
    }
    bridge.write(command + "\n")
  }

  function openPopup() {
    root.popupOpen = true
    quitTimer.stop()
    killTimer.stop()
    if (bridge.running) root.postCommand("sync")
    else bridge.running = true
  }

  function close() {
    root.popupOpen = false
    root.maybeQuitBridge()
  }

  function togglePopup() {
    if (root.popupOpen) root.close()
    else root.openPopup()
  }

  function maybeQuitBridge() {
    if (root.popupOpen || root.reading || root.pendingOpenApp) {
      quitTimer.stop()
      killTimer.stop()
    } else if (bridge.running) {
      quitTimer.restart()
    }
  }

  function launchBigApp() {
    root.pendingOpenApp = false
    handoffTimer.stop()
    var args = [root.homeDir + "/.local/bin/omadictate-pdf-reader"]
    if (root.docPath !== "") args.push(root.docPath)
    Quickshell.execDetached(args)
    root.maybeQuitBridge()
  }

  function openBigApp() {
    root.pendingOpenApp = true
    root.popupOpen = false
    quitTimer.stop()
    killTimer.stop()
    if (bridge.running) {
      bridge.write("handoff\n")
      handoffTimer.restart()
    } else {
      root.launchBigApp()
    }
  }

  Row {
    id: barRow
    anchors.centerIn: parent
    spacing: Style.space(4)

    BarIconButton {
      id: iconButton
      anchors.verticalCenter: parent.verticalCenter
      bar: root.bar
      text: "󰈙"
      tooltipText: root.hasDoc
        ? root.bookTitle + " · " + root.subtitleText
        : strings.t("tooltip")
      onPressed: function(mouseButton) {
        if (mouseButton === Qt.RightButton) root.openBigApp()
        else root.togglePopup()
      }
    }

    Item {
      id: ticker
      visible: root.hasTicker
      anchors.verticalCenter: parent.verticalCenter
      width: root.hasTicker ? root.tickerWidth : 0
      height: 20
      clip: true

      readonly property var layout: root.tickerLayout
      readonly property real activeWidth: layout.ok ? layout.activeWidth : 0
      readonly property real leftEdge: activeWidth / 2

      Text {
        id: activeWordText
        visible: root.showTicker
        textFormat: Text.PlainText
        text: root.showTicker ? ticker.layout.activeWord : ""
        color: root.highlightColor
        font.family: root.bar ? root.bar.fontFamily : Style.font.family
        font.pixelSize: Style.font.body
        font.bold: true
        x: Math.round((ticker.width - activeWordText.implicitWidth) / 2)
        anchors.verticalCenter: parent.verticalCenter
      }

      Repeater {
        model: root.showTicker ? ticker.layout.tokens : []
        delegate: Text {
          required property var modelData
          required property int index
          readonly property bool isActive: root.tickerLayout.ok && index === root.tickerLayout.active
          readonly property var offsetLeft: root.tickerLayout.ok ? root.tickerLayout.offsets[String(index)] : undefined
          visible: !isActive && offsetLeft !== undefined
          textFormat: Text.PlainText
          text: modelData.text
          color: root.bar ? root.bar.barForeground : Commons.Color.foreground
          opacity: 0.62
          font.family: root.bar ? root.bar.fontFamily : Style.font.family
          font.pixelSize: Style.font.body
          x: offsetLeft !== undefined ? Math.round(ticker.width / 2 + offsetLeft) : 0
          anchors.verticalCenter: parent.verticalCenter
        }
      }

      TextMetrics {
        id: tickerMeasure
        font.family: root.bar ? root.bar.fontFamily : Style.font.family
        font.pixelSize: Style.font.body
        font.bold: true
        function widthFor(text) {
          var saved = this.text
          this.text = String(text)
          var w = this.width
          this.text = saved
          return w
        }
      }
    }
  }

  MouseArea {
    anchors.fill: parent
    hoverEnabled: true
    acceptedButtons: Qt.LeftButton | Qt.RightButton
    cursorShape: Qt.PointingHandCursor
    onClicked: function(mouse) {
      if (root.bar) root.bar.hideTooltip(root)
      if (mouse.button === Qt.RightButton) root.openBigApp()
      else root.togglePopup()
    }
    onEntered: {
      if (!root.bar) return
      var tip = root.hasDoc
        ? root.bookTitle + " · " + root.subtitleText
        : strings.t("tooltip")
      root.bar.showTooltip(root, tip)
    }
    onExited: if (root.bar) root.bar.hideTooltip(root)
  }

  Timer {
    id: quitTimer
    interval: 400
    repeat: false
    onTriggered: {
      if (!root.popupOpen && !root.reading && bridge.running) {
        bridge.write("quit\n")
        killTimer.restart()
      }
    }
  }

  Timer {
    id: killTimer
    interval: 700
    repeat: false
    onTriggered: {
      if (!root.popupOpen && !root.reading && bridge.running) bridge.running = false
    }
  }

  Timer {
    id: handoffTimer
    interval: 1200
    repeat: false
    onTriggered: {
      if (!root.pendingOpenApp) return
      if (bridge.running) bridge.running = false
      root.launchBigApp()
    }
  }

  Process {
    id: bridge
    running: false
    stdinEnabled: true
    command: [root.homeDir + "/.local/bin/omadictate-bridge"]
    stdout: SplitParser {
      onRead: function(line) {
        try {
          var view = JSON.parse(String(line))
          if (view && view.type === "view") root.applyView(view)
        } catch (e) {
          // Ignore non-JSON output.
        }
      }
    }
    stderr: SplitParser {
      onRead: function(line) {
        // Diagnostics from the bridge stay out of the UI.
      }
    }
    onRunningChanged: {
      if (running && root.pendingCommand !== "") {
        var command = root.pendingCommand
        root.pendingCommand = ""
        bridge.write(command + "\n")
      }
    }
    onExited: function(exitCode) {
      if (root.pendingOpenApp) {
        root.launchBigApp()
        return
      }
      if (root.popupOpen && exitCode !== 0) {
        root.bridgeFailed = true
        root.status = "error"
      }
    }
  }

  PopupCard {
    id: popup
    anchorItem: iconButton
    bar: root.bar
    owner: root
    open: root.popupOpen
    contentWidth: popup.fittedContentWidth(Style.space(340))
    contentHeight: popup.fittedContentHeight(column.implicitHeight)

    Column {
      id: column
      width: parent.width
      spacing: Style.space(10)

      RowLayout {
        width: parent.width
        spacing: Style.space(10)

        Text {
          textFormat: Text.PlainText
          text: "󰂽"
          color: root.accentColor
          font.family: Style.font.family
          font.pixelSize: Style.font.title
          Layout.alignment: Qt.AlignVCenter
        }

        Column {
          Layout.fillWidth: true
          spacing: Style.space(2)

          Text {
            width: parent.width
            textFormat: Text.PlainText
            text: root.hasDoc ? root.bookTitle : strings.t("empty")
            color: root.popupText
            font.family: Style.font.family
            font.pixelSize: Style.font.title
            font.bold: true
            elide: Text.ElideMiddle
          }

          Text {
            width: parent.width
            textFormat: Text.PlainText
            text: root.subtitleText
            color: root.popupText
            opacity: 0.65
            font.family: Style.font.family
            font.pixelSize: Style.font.bodySmall
            elide: Text.ElideRight
          }
        }
      }

      Rectangle {
        width: parent.width
        height: Math.max(Style.space(132), lyricColumn.implicitHeight + Style.space(24))
        radius: Style.cornerRadius
        color: Qt.rgba(1, 1, 1, 0.04)
        clip: true

        Column {
          id: lyricColumn
          width: parent.width - Style.space(24)
          anchors.centerIn: parent
          spacing: Style.space(6)

          Repeater {
            model: 5
            delegate: Item {
              id: lineItem
              required property int index
              readonly property int lineOffset: index - 2
              readonly property var lineWords: root.lines && root.lines[index] ? root.lines[index] : []
              readonly property string plainText: {
                var parts = []
                for (var i = 0; i < lineWords.length; i++) parts.push(String(lineWords[i][0]))
                return parts.join(" ")
              }
              width: lyricColumn.width
              height: lineOffset === 0 ? currentBox.height : (lineWords.length > 0 ? otherText.implicitHeight : 0)
              visible: lineWords.length > 0

              Text {
                id: otherText
                visible: lineItem.lineOffset !== 0
                width: parent.width
                textFormat: Text.PlainText
                text: lineItem.plainText
                wrapMode: Text.WordWrap
                horizontalAlignment: Text.AlignHCenter
                color: root.popupText
                opacity: Math.abs(lineItem.lineOffset) === 1 ? 0.62 : 0.3
                font.family: Style.font.family
                font.pixelSize: Style.font.body
              }

              Rectangle {
                id: currentBox
                visible: lineItem.lineOffset === 0
                width: parent.width
                height: currentFlow.height + Style.space(16)
                radius: Style.cornerRadius
                color: Qt.rgba(1, 1, 1, 0.07)

                Flow {
                  id: currentFlow
                  x: Style.space(10)
                  y: Style.space(8)
                  width: parent.width - Style.space(20)
                  spacing: Style.space(6)

                  Repeater {
                    model: lineItem.lineWords
                    delegate: Text {
                      required property var modelData
                      textFormat: Text.PlainText
                      text: String(modelData[0])
                      color: modelData[1] === true ? root.highlightColor : root.popupText
                      font.family: Style.font.family
                      font.pixelSize: Style.font.title
                      font.bold: modelData[1] === true
                    }
                  }
                }
              }
            }
          }
        }

        Text {
          anchors.centerIn: parent
          visible: root.hasDoc && !root.hasLines
          width: parent.width - Style.space(32)
          textFormat: Text.PlainText
          text: root.statusLabel
          horizontalAlignment: Text.AlignHCenter
          wrapMode: Text.WordWrap
          color: root.popupText
          opacity: 0.55
          font.family: Style.font.family
          font.pixelSize: Style.font.body
        }

        Text {
          anchors.centerIn: parent
          visible: !root.hasDoc
          width: parent.width - Style.space(32)
          textFormat: Text.PlainText
          text: strings.t("noBook")
          horizontalAlignment: Text.AlignHCenter
          wrapMode: Text.WordWrap
          color: root.popupText
          opacity: 0.65
          font.family: Style.font.family
          font.pixelSize: Style.font.body
        }
      }

      RowLayout {
        width: parent.width
        spacing: Style.space(8)

        Button {
          Layout.fillWidth: true
          Layout.preferredHeight: Style.space(36)
          iconText: root.reading && !root.paused ? "󰏤" : "󰐊"
          text: root.reading && !root.paused
            ? strings.t("pause")
            : (root.paused ? strings.t("resume") : strings.t("read"))
          enabled: root.hasDoc && !root.bridgeFailed
          onClicked: root.postCommand("toggle")
        }

        Button {
          Layout.preferredWidth: Style.space(36)
          Layout.preferredHeight: Style.space(36)
          iconText: "󰓛"
          tooltipText: strings.t("stop")
          enabled: root.reading
          onClicked: root.postCommand("stop")
        }

        Button {
          Layout.preferredHeight: Style.space(36)
          iconText: "󰏌"
          text: strings.t("openApp")
          tooltipText: strings.t("openAppTooltip")
          onClicked: root.openBigApp()
        }
      }
    }
  }
}
