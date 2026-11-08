// HK-47-panelen (idé 11). Läser bara: en GET mot läsproxyn som remarkable-panel kör på datorn och når plattan
// genom en omvänd ssh-tunnel. Panelen skickar aldrig något till HK-47.
import QtQuick 2.5

Rectangle {
    id: rot
    anchors.fill: parent
    color: "white"

    property string adress: "http://127.0.0.1:4750/panel.json"
    property var panel: null
    property string fel: ""
    property bool hamtar: false

    signal close
    function unloading() {
        uppdatering.stop();
    }

    function hamta() {
        if (hamtar)
            return;
        hamtar = true;
        const begaran = new XMLHttpRequest();
        begaran.onreadystatechange = function () {
            if (begaran.readyState !== XMLHttpRequest.DONE)
                return;
            hamtar = false;
            if (begaran.status === 200) {
                try {
                    panel = JSON.parse(begaran.responseText);
                    fel = "";
                } catch (e) {
                    fel = "Svaret från datorn gick inte att läsa.";
                }
            } else if (begaran.status === 503) {
                fel = "Datorn svarar, men HK-47 gör det inte.";
            } else {
                fel = "Panelen når inte datorn. Kör remarkable-panel där.";
            }
        };
        begaran.open("GET", adress);
        begaran.send();
    }

    Timer {
        id: uppdatering
        interval: 60000
        repeat: true
        running: true
        triggeredOnStart: true
        onTriggered: rot.hamta()
    }

    Column {
        anchors.fill: parent
        anchors.margins: 80
        spacing: 28

        Row {
            width: parent.width
            Text {
                text: "HK-47"
                font.pixelSize: 72
                font.bold: true
                width: parent.width - knappar.width
            }
            Row {
                id: knappar
                spacing: 20
                Repeater {
                    model: [{ "namn": "Uppdatera", "gor": "hamta" }, { "namn": "Stäng", "gor": "stang" }]
                    Rectangle {
                        width: 220; height: 80
                        border.width: 3; border.color: "black"; radius: 10
                        Text { anchors.centerIn: parent; text: modelData.namn; font.pixelSize: 32 }
                        MouseArea {
                            anchors.fill: parent
                            onClicked: modelData.gor === "hamta" ? rot.hamta() : rot.close()
                        }
                    }
                }
            }
        }

        Text {
            width: parent.width
            wrapMode: Text.WordWrap
            font.pixelSize: 34
            color: "#444444"
            text: rot.fel !== "" ? rot.fel
                : rot.panel === null ? "Hämtar läget …"
                : "Läget " + rot.panel.tid
                  + (rot.panel.nasta_runda ? " · nästa runda " + rot.panel.nasta_runda : "")
                  + (rot.panel.forbrukning !== null ? " · veckans förbrukning " + rot.panel.forbrukning + " %" : "")
        }

        Rectangle {
            visible: rot.panel !== null && rot.panel.nodlage
            width: parent.width; height: 90
            color: "black"
            Text {
                anchors.centerIn: parent
                text: "Nödläge: reservdroiderna är väckta"
                color: "white"; font.pixelSize: 36; font.bold: true
            }
        }

        Text { text: "Väntar på dig"; font.pixelSize: 48; font.bold: true; visible: rot.panel !== null }
        Text {
            visible: rot.panel !== null && rot.panel.vantar.length === 0
            text: "Inget förslag väntar."
            font.pixelSize: 36
        }
        Repeater {
            model: rot.panel === null ? [] : rot.panel.vantar
            Text {
                width: parent.width
                wrapMode: Text.WordWrap
                text: "• " + modelData
                font.pixelSize: 36
            }
        }

        Item { width: 1; height: 20 }
        Text { text: "Droider"; font.pixelSize: 48; font.bold: true; visible: rot.panel !== null }
        Repeater {
            model: rot.panel === null ? [] : rot.panel.droider
            Row {
                width: parent.width
                Text { text: modelData.namn; font.pixelSize: 36; width: parent.width * 0.6; elide: Text.ElideRight }
                Text {
                    text: modelData.senast ? "rapport " + modelData.senast : "ingen rapport"
                    font.pixelSize: 36; color: "#444444"
                }
            }
        }
    }
}
