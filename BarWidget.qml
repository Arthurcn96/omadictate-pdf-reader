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
  property int pageNumber: 0
  property int pageTotal: 0
  property bool reading: false
  property bool paused: false
  property string status: "empty"
  property string errorText: ""
  property var lines: [[], [], [], [], []]
  property bool bridgeFailed: false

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

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight

  function applyView(view) {
    root.bridgeFailed = false
    root.hasDoc = view.hasDoc === true
    root.bookTitle = String(view.title || "")
    root.docPath = String(view.path || "")
    root.highlightColor = String(view.highlightColor || "#FFD166")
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
    if (root.popupOpen || root.reading) {
      quitTimer.stop()
      killTimer.stop()
    } else if (bridge.running) {
      quitTimer.restart()
    }
  }

  function openBigApp() {
    if (root.reading) root.postCommand("stop")
    root.popupOpen = false
    var args = [root.homeDir + "/.local/bin/omadictate-pdf-reader"]
    if (root.docPath !== "") args.push(root.docPath)
    Quickshell.execDetached(args)
    root.maybeQuitBridge()
  }

  WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    text: ""
    hasVisualContent: true
    active: root.reading
    tooltipText: strings.t("tooltip")
    onPressed: function(mouseButton) {
      if (mouseButton === Qt.RightButton) root.openBigApp()
      else root.togglePopup()
    }

    Image {
      anchors.centerIn: parent
      width: 18
      height: 18
      source: Qt.resolvedUrl("assets/omadictate-pdf-reader.png")
      fillMode: Image.PreserveAspectFit
      smooth: true
    }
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
      if (root.popupOpen && exitCode !== 0) {
        root.bridgeFailed = true
        root.status = "error"
      }
    }
  }

  PopupCard {
    id: popup
    anchorItem: button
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
