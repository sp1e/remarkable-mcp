// Datorn på plattan: ett fönster på datorn som stillbild. Läser bara, från servern som remarkable-eink kör på
// datorn och som plattan når genom en omvänd ssh-tunnel. Appen frågar efter en kort version och hämtar bilden
// först när versionen är ny, så att e-ink-skärmen inte ritas om i onödan.
import QtQuick 2.5

Rectangle {
    id: rot
    anchors.fill: parent
    color: "white"

    property string adress: "http://127.0.0.1:4751"
    property string begard: ""
    property int fram: 0
    property string fel: ""
    property bool hamtar: false
    property bool meny: false

    signal close
    function unloading() {
        uppdatering.stop();
        menytid.stop();
    }

    function fraga() {
        if (hamtar)
            return;
        hamtar = true;
        const begaran = new XMLHttpRequest();
        begaran.onreadystatechange = function () {
            if (begaran.readyState !== XMLHttpRequest.DONE)
                return;
            hamtar = false;
            if (begaran.status === 200) {
                fel = "";
                visa(begaran.responseText.trim());
            } else if (begaran.status === 503) {
                fel = "Fönstret hittas inte";
            } else {
                fel = "Datorn svarar inte";
            }
        };
        begaran.open("GET", adress + "/version");
        begaran.send();
    }

    // Den nya bilden laddas i den dolda av de två bildytorna och byts in när den är klar. Då blinkar inte
    // skärmen vit medan bilden hämtas.
    function visa(version) {
        if (version === "" || version === begard)
            return;
        begard = version;
        (fram === 0 ? bildB : bildA).source = adress + "/skarm.png?v=" + version;
    }

    function laddad(nummer, bild) {
        if (nummer === fram)
            return;
        if (bild.status === Image.Ready) {
            fram = nummer;
            (nummer === 0 ? bildB : bildA).source = "";
        } else if (bild.status === Image.Error) {
            begard = "";
            fel = "Datorn svarar inte";
        }
    }

    // Timern står still när appen inte syns, så att den inte väcker plattan i bakgrunden.
    Timer {
        id: uppdatering
        interval: 2000
        repeat: true
        running: rot.visible && Qt.application.state !== Qt.ApplicationSuspended
                 && Qt.application.state !== Qt.ApplicationHidden
        triggeredOnStart: true
        onTriggered: rot.fraga()
    }

    Timer {
        id: menytid
        interval: 6000
        onTriggered: rot.meny = false
    }

    Image {
        id: bildA
        anchors.fill: parent
        visible: rot.fram === 0
        fillMode: Image.PreserveAspectFit
        cache: false
        smooth: false
        onStatusChanged: rot.laddad(0, bildA)
    }

    Image {
        id: bildB
        anchors.fill: parent
        visible: rot.fram === 1
        fillMode: Image.PreserveAspectFit
        cache: false
        smooth: false
        onStatusChanged: rot.laddad(1, bildB)
    }

    MouseArea {
        anchors.fill: parent
        onClicked: {
            rot.meny = !rot.meny;
            if (rot.meny)
                menytid.restart();
        }
    }

    Rectangle {
        visible: rot.fel !== "" && !rot.meny
        anchors.bottom: parent.bottom
        width: parent.width; height: 48
        color: "white"
        Text { anchors.centerIn: parent; text: rot.fel; font.pixelSize: 26; color: "#444444" }
    }

    Rectangle {
        visible: rot.meny
        anchors.bottom: parent.bottom
        width: parent.width; height: 140
        color: "white"
        border.width: 3; border.color: "black"
        Rectangle {
            anchors.centerIn: parent
            width: 260; height: 80
            border.width: 3; border.color: "black"; radius: 10
            Text { anchors.centerIn: parent; text: "Stäng"; font.pixelSize: 32 }
            MouseArea { anchors.fill: parent; onClicked: rot.close() }
        }
    }
}
