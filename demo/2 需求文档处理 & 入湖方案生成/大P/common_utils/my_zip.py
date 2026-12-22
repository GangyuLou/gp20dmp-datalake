import os
import zipfile


def makeZip(dirName,zipfileName): 
    """ 
    压缩文件夹 
    :param v_dirname: 目标文件夹路径 
    :param v_zipfilename: 压缩后的zip文件路径 
    :return: 
    """ 
    filelist = [] 
    if os.path.isfile(dirName): 
        filelist.append(dirName) 
    else: 
        for root, dirs, files in os.walk(dirName): 
            for name in files: 
                filelist.append(os.path.join(root,name)) 
    zf = zipfile.ZipFile(zipfileName,"w",zipfile.zlib.DEFLATED) 
    for tar in filelist: 
        arcname = tar[len(dirName):] 
        zf.write(tar,arcname) 
    zf.close()