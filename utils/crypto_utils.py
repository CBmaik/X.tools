from Crypto.Cipher import AES
from Crypto.Util.Padding import unpad

def decrypt_dev_sec(dev_sec, secret_key):
    """
    解密网关 register 返回的 devSec、triadAuth/autoDiscover 返回的 info 等字段。

    AES-ECB + PKCS7；密钥为 secret_key 的 UTF-8 十六进制表示，左侧补 0 至 32 字节。

    Args:
        dev_sec: 密文（Hex 字符串）
        secret_key: 密钥明文（ProdSecret、解密后的 devSec，或网关 devSn）

    Returns:
        解密后的明文
    """
    try:
        secret_hex = secret_key.encode('utf-8').hex()
        
        # 转换为字节并补0到256bit（32字节）
        key_bytes = bytes.fromhex(secret_hex)
        key_bytes = key_bytes.ljust(32, b'\0')
        
        # 解密数据
        encrypted_data = bytes.fromhex(dev_sec)
        cipher = AES.new(key_bytes, AES.MODE_ECB)
        decrypted = cipher.decrypt(encrypted_data)
        
        # 尝试去除PKCS7填充
        try:
            result = unpad(decrypted, AES.block_size, style='pkcs7').decode('utf-8')
        except ValueError:
            # 如果填充错误，尝试直接解码
            result = decrypted.decode('utf-8', errors='ignore').strip()
            print(f"去除填充时出错，直接解码结果: {result}")
        
        return result
    except Exception as e:
        print(f"解密过程出错: {str(e)}")
        print(f"dev_sec: {dev_sec}")
        print(f"secret_key: {secret_key}")
        raise
