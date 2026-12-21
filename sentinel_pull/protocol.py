"""Versioned, domain-separated publication/acknowledgement data (stdlib only)."""
import datetime as dt
import hashlib

from sentinel_remote.common import canonical, decode, descriptor, hex_digest, identifier, object_id, require

PUBLICATION='backup-sentinel-pull/1'
ACK='backup-sentinel-local-ack/1'
BUNDLE={'payload.age','transfer.json','transfer.sig','publication.json','publication.sig'}


def utc(value):
    require(isinstance(value,str) and value.endswith('Z'))
    return dt.datetime.fromisoformat(value).timestamp()


def publication(data,desc,now=None,max_age=366*86400):
    require(set(data)=={'format','agent_id','system_id','object_id','signing_key_id','created_at','sequence','descriptor_sha256'})
    require(data['format']==PUBLICATION)
    descriptor(desc)
    for name in ('agent_id','system_id','object_id','signing_key_id'):
        require(data[name]==desc[name])
    require(type(data['sequence']) is int and 0<data['sequence']<2**63)
    require(data['descriptor_sha256']==hashlib.sha256(canonical(desc)).hexdigest())
    created=utc(data['created_at'])
    if now is not None:
        require(now-max_age<=created<=now+120,'publication outside time policy')
    return data


def acknowledgement(data,desc,pub):
    require(set(data)=={'format','receipt_id','agent_id','system_id','object_id','publication_sha256','payload_sha256','verified_at','disposition','cleanup_authorized'})
    require(data['format']==ACK and data['disposition']=='stored_verified' and data['cleanup_authorized'] is False)
    object_id(data['receipt_id'])
    for key in ('agent_id','system_id','object_id'):
        require(data[key]==desc[key])
    require(data['payload_sha256']==desc['payload_sha256'])
    require(data['publication_sha256']==hashlib.sha256(canonical(pub)).hexdigest())
    utc(data['verified_at'])
    return data


def load_publication(raw,desc):
    data=decode(raw)
    require(raw==canonical(data))
    return publication(data,desc)
