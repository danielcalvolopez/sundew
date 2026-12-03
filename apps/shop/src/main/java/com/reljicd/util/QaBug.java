package com.reljicd.util;

public final class QaBug {

    private QaBug() {
    }

    public static boolean on(String flag) {
        return flag.equals(System.getenv("QA_BUG"));
    }
}
