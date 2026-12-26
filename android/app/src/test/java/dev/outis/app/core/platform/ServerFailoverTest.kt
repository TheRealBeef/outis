package dev.outis.app.core.platform

import org.junit.Assert.assertEquals
import org.junit.Test

class ServerFailoverTest {

    @Test fun neverFallsBackToPlainHttpOffTheTailnet() {
        val c = ServerFailover.candidates(
            "https://outis-host.tail.ts.net",
            listOf("http://192.168.1.5:7011", "http://outis.example.com", "http://100.101.102.103:7011",
                "http://outis-host.tail.ts.net:7011", "https://outis.example.com/", "outis.example.org", "ftp://x"),
        )
        assertEquals(
            listOf("https://outis-host.tail.ts.net", "http://100.101.102.103:7011", "http://outis-host.tail.ts.net:7011",
                "https://outis.example.com", "https://outis.example.org"),
            c,
        )
    }
}
