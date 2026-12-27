FROM python:3.7

ENV be_port=3700
ENV fe_port=8000
ENV ip=''

#RUN mv /etc/apt/sources.list /etc/apt/sources.list.bak && \
#    echo deb http://mirrors.ustc.edu.cn/debian bullseye main >> /etc/apt/sources.list && \
#    echo deb-src http://mirrors.ustc.edu.cn/debian bullseye main >> /etc/apt/sources.list && \
#    echo deb http://mirrors.ustc.edu.cn/debian-security/ bullseye-security main >>/etc/apt/sources.list && \
#    echo deb-src http://mirrors.ustc.edu.cn/debian-security/ bullseye-security main >>/etc/apt/sources.list && \
#    echo deb http://mirrors.ustc.edu.cn/debian bullseye-updates main >>/etc/apt/sources.list && \
#    echo deb-src http://mirrors.ustc.edu.cn/debian bullseye-updates main >>/etc/apt/sources.list
#替换结束
RUN apt-get clean

WORKDIR ./
COPY build/ffserver.tar ./
RUN tar -xvf ffserver.tar
RUN rm ffserver.tar

ENV PATH="/:${PATH}"
RUN apt-get update && apt-get -y install cron screen sqlite3 libvdpau-dev libva-dev vim nginx gettext
RUN if [ "$(uname -m)" = "x86_64" ]; then \
    ln -s /usr/lib/x86_64-linux-gnu/libva.so.2 /usr/lib/x86_64-linux-gnu/libva.so.1; \
    fi
RUN if [ "$(uname -m)" = "x86_64" ]; then \
    ln -s /usr/lib/x86_64-linux-gnu/libva-drm.so.2 /usr/lib/x86_64-linux-gnu/libva-drm.so.1; \
    fi
RUN if [ "$(uname -m)" = "x86_64" ]; then \
    ln -s /usr/lib/x86_64-linux-gnu/libva-x11.so.2 /usr/lib/x86_64-linux-gnu/libva-x11.so.1; \
    fi
# cron
COPY build/ffcronfile cronfile
RUN chmod 0644 cronfile
RUN crontab cronfile
RUN touch /tmp/start_ff_app.log


# web
#RUN cd web; npm run build # 是在docker内， host上已经做过了
COPY /web/dist/ web/
COPY build/nginx.conf /etc/nginx/nginx.conf.sample


# backend
ADD requirements.txt ./
RUN pip install -r requirements.txt -i https://mirrors.aliyun.com/pypi/simple/
ADD ./ ./

COPY build/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh
ENTRYPOINT ["/entrypoint.sh"]

