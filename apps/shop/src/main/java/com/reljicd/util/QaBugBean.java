package com.reljicd.util;

import org.springframework.stereotype.Component;

/** Templates call this as ${@qaBug.on('i01')}. */
@Component("qaBug")
public class QaBugBean {

    public boolean on(String flag) {
        return QaBug.on(flag);
    }
}
