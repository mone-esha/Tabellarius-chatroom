import socket
import threading

nickname= input("Choose a nickname: ")
if nickname=='admin':
    pwd= input("Enter Password for admin: ")



client= socket.socket(socket.AF_INET, socket.SOCK_STREAM)
client.connect(('127.0.0.1', 55555))

def receive():
    while True:
        global stop_thread
        if stop_thread:
            break
        try:
            msg= client.recv(1024).decode('ascii')
            if msg=='NICK':
                client.send(nickname.encode('ascii'))
                next_msg= client.recv(1024).decode('ascii')
                if next_msg=='PASS':
                    client.send(pwd.encoded('ascii'))
                    if client.recv(1024).decode('ascii')=='REFUSE':
                        print("Connection was refused! Wrong password")
                        stop_thread= True
            else:
                print(msg)

        except:
            print("An error occured")
            client.close()
            break

def write():
    while True:
        msg= f'{nickname}:{input("")}'
        client.send(msg.encode('ascii'))

receive_thread= threading.Thread(target=receive)
receive_thread.start()

write_thread= threading.Thread(target=write)
write_thread.start()
